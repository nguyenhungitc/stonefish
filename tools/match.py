#!/usr/bin/env python3
"""Lean refereed match runner for Stonefish development (chaotic jieqi).

Referee: the project's native rules library (tools/native/stonefish), which also writes what each side is told: reveals
are public; a captured face-down piece is shown to the capturer only.
Truth: seeded hidden deals (stonefish.referee.deal). Games are played in duplicate pairs (same deal, colours swapped).

Usage example:
  python3 tools/match.py --engine new=build/stonefish --engine old=/path/to/other/stonefish:Threads=1 \
      --games 200 --movetime 200 --concurrency 4 --out runs/test1

An engine is name=path[:Option=value,...] or name=random (uniformly random legal moves). Options that start with '@'
are settings of the match: @movetime=MS, @depth=N, @nodes=N (instead of the match's limit), @ponder=0/1.
EvalFile must be an absolute path, because each engine runs in its own directory.
"""
import argparse
import hashlib
import json
import math
import queue
import random
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if "stonefish" not in sys.modules:  # the referee's Python side, tools/stonefish (next to this file)
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from stonefish.referee import StonefishGame, StonefishRules, Verdict, Viewer, deal  # noqa: E402

START_FEN = "xxxxxxxxx/9/1x5x1/x1x1x1x1x/9/9/X1X1X1X1X/1X5X1/9/XXXXXXXXX w R2A2C2P5N2B2K1r2a2c2p5n2b2k1 0 1 0 0 - -"
RED, BLACK = Viewer.RED, Viewer.BLACK
MAX_PLIES = 1000


class EngineError(RuntimeError):
    pass


class Engine:
    def __init__(self, name, argv, cwd=None, options=None):
        self.name = name
        self.proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, bufsize=1)
        self.lines = queue.Queue()
        threading.Thread(target=self._reader, daemon=True).start()
        self.send("uci")
        self.wait_for("uciok", 60)  # start-up is not thinking time; the Node.js adapter needed over 10 s on a loaded host
        for k, v in (options or {}).items():
            self.send(f"setoption name {k} value {v}")
        self.send("isready")
        seen = []
        self.wait_for("readyok", 30, seen)
        # A network that was named and not loaded (Stonefish then falls back on its embedded one): no game.
        failed = [line for line in seen if "EvalFile load failed" in line]
        if failed:
            self.close()
            raise EngineError(f"{name}: {failed[0].removeprefix('info string ')}")

    def _reader(self):
        for line in self.proc.stdout:
            self.lines.put(line.rstrip("\n"))
        self.lines.put(None)

    def send(self, text):
        try:
            self.proc.stdin.write(text + "\n")
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError) as e:
            raise EngineError(f"{self.name}: write failed: {e}")

    def wait_for(self, prefix, timeout, seen=None):
        """The first line that starts with prefix; the lines before it go to seen (a list) when given."""
        deadline = time.monotonic() + timeout
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise EngineError(f"{self.name}: timeout waiting for {prefix}")
            try:
                line = self.lines.get(timeout=left)
            except queue.Empty:
                raise EngineError(f"{self.name}: timeout waiting for {prefix}")
            if line is None:
                raise EngineError(f"{self.name}: process exited")
            if line.startswith(prefix):
                return line
            if seen is not None:
                seen.append(line)

    def new_game(self):
        self.send("ucinewgame")
        self.send("isready")
        self.wait_for("readyok", 30)

    def killed(self):
        """Something outside the game killed the engine (Ctrl-C, a stopped script, no memory left): not its fault."""
        try:
            return self.proc.wait(timeout=1) in (-signal.SIGINT, -signal.SIGTERM, -signal.SIGKILL, -signal.SIGHUP)
        except subprocess.TimeoutExpired:
            return False

    def go(self, tokens, go_args, timeout, game=None):
        self.t_start = time.monotonic()
        self.send("position fen " + START_FEN + (" moves " + " ".join(tokens) if tokens else ""))
        self.send("go " + go_args)
        deadline = time.monotonic() + timeout
        last_info = ""
        vtime = None  # NodesTime: the engine reports the virtual (node-based) time it used
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise EngineError(f"{self.name}: no bestmove in time")
            try:
                line = self.lines.get(timeout=left)
            except queue.Empty:
                raise EngineError(f"{self.name}: no bestmove in time")
            if line is None:
                raise EngineError(f"{self.name}: process exited")
            if line.startswith("info") and " score " in line:
                last_info = line
            if line.startswith("info string vtime "):
                vtime = int(line.split()[3])
            if line.startswith("bestmove"):
                self.last_ms = vtime if vtime is not None else (time.monotonic() - self.t_start) * 1000
                parts = line.split()
                return (parts[1] if len(parts) > 1 else "(none)"), last_info

    def ponder(self, tokens):
        self.send("position fen " + START_FEN + (" moves " + " ".join(tokens) if tokens else ""))
        self.send("go infinite")
        self.pondering = True

    def stop_ponder(self):
        if getattr(self, "pondering", False):
            self.pondering = False
            self.send("stop")
            self.wait_for("bestmove", 10)

    def close(self):
        try:
            self.send("quit")
            self.proc.wait(timeout=2)
        except Exception:
            self.proc.kill()


class RandomBot:
    """Uniformly random legal moves."""

    def killed(self):
        return False

    def __init__(self, name, seed):
        self.name, self.random, self.last_ms = name, random.Random(seed), 0

    def go(self, tokens, go_args, timeout, game=None):
        return self.random.choice(game.legal_moves()), ""

    def nothing(self, *_):
        pass

    new_game = stop_ponder = ponder = close = nothing


def make_engine(spec, options, seed):
    if spec["argv"] == ["random"]:
        return RandomBot(spec["name"], seed)
    return Engine(spec["name"], spec["argv"], spec.get("cwd"), options)


def parse_engine(spec):
    """name=path[:opt=val,opt=val]."""
    name, _, rest = spec.partition("=")
    path, _, opts = rest.partition(":")
    options = {}
    for kv in filter(None, opts.split(",")):
        k, _, v = kv.partition("=")
        options[k] = v
    p = Path(path)
    if not p.is_absolute():
        p = ROOT / p
    d = dict(argv=["random"], cwd=None) if path == "random" else dict(argv=[str(p)], cwd=str(p.parent))
    # Options starting with '@' are harness settings, not UCI options (e.g. @movetime=500).
    d["harness"] = {k[1:]: v for k, v in options.items() if k.startswith("@")}
    d["options"] = {k: v for k, v in options.items() if not k.startswith("@")}
    d["name"] = name
    return d


def score_of(info):
    parts = info.split()
    if "score" not in parts:
        return None
    i = parts.index("score")
    kind, val = parts[i + 1], int(parts[i + 2])
    return val if kind == "cp" else (30000 - abs(val)) * (1 if val > 0 else -1)


def opening_move(rules, game, dark, rnd):
    """A uniformly random legal move that does not decide the game: it takes no face-down piece, which may be a king, and
    does not leave the mover's king to be taken (any legal move when there is no such move). dark: the pieces still
    face down."""
    square = lambda name: int(name[1]) * 9 + "abcdefghi".index(name[0])
    moves = sorted(game.legal_moves())
    rnd.shuffle(moves)
    fen = game.fen(Viewer.REFEREE)
    for mv in moves:
        if square(mv[2:4]) in dark:
            continue
        with StonefishGame(rules, fen) as trial:
            if trial.play(mv[:4] + dark.get(square(mv[:2]), "")) is Verdict.ACCEPTED and not trial.state().mover_exposed:
                return mv
    return moves[0]


def play_game(rules, truth, red_spec, black_spec, go_args, hash_mb, threads, move_timeout, record_scores=False, tc=None,
              ponder=False, random_plies=0, random_seed=0, time_margin_ms=0, adjudicate=0, full_info=False):
    """Returns (result for Red 1 / 0.5 / 0, reason, moves). truth: a deal, {square: piece under the face-down one}.
    tc: (base_ms, inc_ms) for real clocks; go_args/move_timeout are then ignored.
    random_plies: the first 0..random_plies plies (drawn from random_seed) are random moves chosen by the harness
    (opening_move), not by the engines: opening diversity for data generation. Not for rated matches. A pair (lo, hi)
    draws the number from lo..hi instead (fishtest).
    time_margin_ms: how far an engine may overrun its clock before it loses on time.
    adjudicate: if > 0, a game ends when the side to move reports a mate against itself (it resigns), or when both
    sides' last four scores are at least this many centipawns for the same side.
    full_info: both sides are told the identity of a captured face-down piece (not only the capturer).
    An engine that crashes or does not answer loses; one that cannot be started, or that was killed from outside, is no
    result: EngineError."""
    rnd = random.Random(random_seed)
    if isinstance(random_plies, (tuple, list)):
        lo, hi = random_plies
        nrand = rnd.randint(lo, max(lo, hi))
    else:
        nrand = rnd.randint(0, random_plies) if random_plies > 0 else 0
    last_scores = {RED: [], BLACK: []}  # as Red sees them
    dark = dict(truth)  # the pieces still face down
    engines, own_go, own_timeout, ponders = {}, {}, {}, {}
    tokens = {RED: [], BLACK: []}
    moves = []
    clock = {RED: tc[0], BLACK: tc[0]} if tc else None
    spec_of = {RED: red_spec, BLACK: black_spec}
    square = lambda name: int(name[1]) * 9 + "abcdefghi".index(name[0])
    try:
        for color, spec in spec_of.items():
            opts = {"Hash": hash_mb, "Threads": threads}
            opts.update(spec["options"])
            engines[color] = make_engine(spec, opts, f"{random_seed} {color.name}")
            engines[color].new_game()
            harness = spec.get("harness", {})
            own_go[color], own_timeout[color] = go_args, move_timeout
            for limit in ("movetime", "depth", "nodes"):
                if limit in harness:
                    own_go[color] = f"{limit} {harness[limit]}"
                    own_timeout[color] = int(harness[limit]) / 1000 * 3 + 5 if limit == "movetime" else 600
            ponders[color] = bool(int(harness["ponder"])) if "ponder" in harness else ponder
        with StonefishGame(rules) as game:
            while True:
                state = game.state()
                side = RED if state.red_to_move else BLACK
                lost = 0.0 if side is RED else 1.0  # the result when the side to move loses
                if state.outcome:
                    winner, reason = state.outcome
                    return {None: 0.5, 1: 1.0, 2: 0.0}[winner], reason, moves
                if len(moves) >= MAX_PLIES:
                    return 0.5, "MAX_PLIES", moves
                eng = engines[side]
                randomised = len(moves) < nrand
                if clock and not any(limit in spec_of[side].get("harness", {}) for limit in ("movetime", "depth", "nodes")):
                    ga = f"wtime {int(clock[RED])} btime {int(clock[BLACK])} winc {tc[1]} binc {tc[1]}"
                    to = max(clock[side], 0) / 1000 + 5
                    if int(spec_of[side]["options"].get("NodesTime", 0) or 0) > 0:
                        to = to * 20 + 60  # virtual clock: wall time depends on host load
                else:
                    ga, to = own_go[side], own_timeout[side] or 60
                try:
                    eng.stop_ponder()
                    if randomised:
                        mv, info = opening_move(rules, game, dark, rnd), ""
                    else:
                        mv, info = eng.go(tokens[side], ga, to, game)
                except EngineError as e:
                    if eng.killed():
                        raise EngineError(f"{e} (killed from outside)") from e
                    return lost, f"engine failure: {e}", moves
                if clock and not randomised and not isinstance(eng, RandomBot):
                    clock[side] -= eng.last_ms
                    if clock[side] < -time_margin_ms:
                        return lost, "TIME_FORFEIT", moves
                    clock[side] += tc[1]
                try:
                    reveal, victim = dark.get(square(mv[:2])), dark.get(square(mv[2:4]))
                    verdict = game.play(mv[:4] + (reveal or "") + (victim or ""))
                except (ValueError, IndexError):
                    verdict = Verdict.BAD_TEXT
                if verdict is not Verdict.ACCEPTED:  # an illegal move forfeits
                    return lost, f"illegal move {mv} by {eng.name}: {verdict.name}", moves
                dark.pop(square(mv[:2]), None)
                dark.pop(square(mv[2:4]), None)
                for color in tokens:
                    tokens[color].append(game.record(len(moves), Viewer.REFEREE if full_info else color))
                entry = {"m": mv[:4], "r": reveal, "c": victim}  # c: the face-down piece taken
                if randomised:
                    entry["rand"] = 1
                if record_scores and not randomised:
                    entry["s"] = score_of(info)
                if clock and not randomised:
                    entry["t"] = round(eng.last_ms)
                moves.append(entry)
                sc = score_of(info) if adjudicate > 0 and not randomised and info else None
                if sc is not None:
                    if sc <= -29000:  # the side that moved sees itself mated: it resigns
                        return lost, "ADJUDICATION_MATE", moves
                    last_scores[side] = (last_scores[side] + [sc if side is RED else -sc])[-4:]
                    both = last_scores[RED] + last_scores[BLACK]
                    if len(both) == 8 and min(both) >= adjudicate:
                        return 1.0, "ADJUDICATION", moves
                    if len(both) == 8 and max(both) <= -adjudicate:
                        return 0.0, "ADJUDICATION", moves
                if ponders[side]:
                    try:
                        eng.ponder(tokens[side])
                    except EngineError:
                        pass  # a failed ponder start surfaces at the engine's next go
    finally:
        for e in engines.values():
            e.close()


def elo_from_score(s):
    s = min(max(s, 1e-6), 1 - 1e-6)
    return -400 * math.log10(1 / s - 1)


def summarize(results, a, b):
    """results: list of (pair_index, a_is_red, score_for_a)."""
    n = len(results)
    if not n:
        return {}
    w = sum(1 for r in results if r[2] == 1.0)
    d = sum(1 for r in results if r[2] == 0.5)
    l = n - w - d
    s = (w + 0.5 * d) / n
    var = (w * (1 - s) ** 2 + d * (0.5 - s) ** 2 + l * (0 - s) ** 2) / n
    se = math.sqrt(var / n) if n > 1 else 0.5
    # Pentanomial over complete pairs.
    pairs = {}
    for pi, red, sc in results:
        pairs.setdefault(pi, []).append(sc)
    ps = [sum(v) / 2 for v in pairs.values() if len(v) == 2]
    pent = None
    if len(ps) > 1:
        m = sum(ps) / len(ps)
        pv = sum((x - m) ** 2 for x in ps) / len(ps)
        pse = math.sqrt(pv / len(ps))
        pent = dict(pairs=len(ps), score=m, elo=elo_from_score(m), elo_lo=elo_from_score(m - 1.96 * pse),
                    elo_hi=elo_from_score(m + 1.96 * pse))
    return dict(a=a, b=b, games=n, w=w, d=d, l=l, score=s, elo=elo_from_score(s),
                elo_lo=elo_from_score(s - 1.96 * se), elo_hi=elo_from_score(s + 1.96 * se), pent=pent)


def fingerprint(args, engines):
    """What the games of a match depend on: games played with anything else are not continued by --resume."""
    def digest(path):
        p = Path(path)
        return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None

    def engine(e):
        net = e["options"].get("EvalFile")
        net = net and (digest(net) or digest(Path(e["cwd"] or ".") / net))
        return dict(program=digest(e["argv"][0]) or e["argv"][0], harness=e["harness"], net=net,
                    options={k: v for k, v in sorted(e["options"].items()) if k != "EvalFile"})
    keys = ("seed", "tc", "movetime", "depth", "nodes", "hash", "threads", "ponder", "random_plies", "scores")
    return dict({k: getattr(args, k) for k in keys}, engines={e["name"]: engine(e) for e in engines})


def sprt_llr(results, elo0, elo1, model="logistic"):
    """Generalized SPRT log-likelihood ratio on complete pairs (pentanomial): the exact maximum-likelihood ratio of
    sprt.py, with logistic or normalized Elo bounds."""
    if str(Path(__file__).resolve().parent) not in sys.path:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
    import sprt  # tools/sprt.py
    counts = sprt.pentanomial(results)
    n = sum(counts)
    return (0.0 if n < 50 else sprt.llr(counts, elo0, elo1, model)), n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", action="append", required=True, help="name=path[:Opt=val,...] (exactly two)")
    ap.add_argument("--games", type=int, default=100, help="total games (rounded up to pairs)")
    ap.add_argument("--movetime", type=int, default=0)
    ap.add_argument("--tc", default="", help="base+inc in seconds, e.g. 10+0.1")
    ap.add_argument("--depth", type=int, default=0)
    ap.add_argument("--nodes", type=int, default=0)
    ap.add_argument("--hash", type=int, default=64)
    ap.add_argument("--threads", type=int, default=1)
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--seed", type=int, default=20261001)
    ap.add_argument("--out", required=True)
    ap.add_argument("--scores", action="store_true", help="record engine scores per move")
    ap.add_argument("--resume", action="store_true", help="continue OUT/games.jsonl; when the engines, their networks or the settings are not the same "
                         "(OUT/match.json), its games are set aside and the match starts again")
    ap.add_argument("--ponder", action="store_true", help="both engines think on the opponent's time (go infinite)")
    ap.add_argument("--random-plies", type=int, default=0,
                    help="data generation: up to this many random opening plies per deal (same for both games of a pair)")
    ap.add_argument("--sprt-model", choices=("logistic", "normalized"), default="logistic",
                    help="SPRT Elo model: logistic (default) or normalized (nElo bounds)")
    ap.add_argument("--sprt", nargs=2, type=float, metavar=("ELO0", "ELO1"),
                    help="stop early when the GSPRT accepts H0 or H1")
    ap.add_argument("--sprt-alpha", type=float, default=0.05,
                    help="SPRT: the risk of accepting H1 when H0 is true (default 0.05; beta is 0.05)")
    args = ap.parse_args()
    if len(args.engine) != 2:
        sys.exit("need exactly two --engine")
    A, B = (parse_engine(s) for s in args.engine)
    out = Path(args.out)
    if not out.is_absolute():
        out = ROOT / out
    out.mkdir(parents=True, exist_ok=True)
    rules = StonefishRules()
    npairs = (args.games + 1) // 2
    rng = random.Random(args.seed)
    seeds = [rng.getrandbits(63) for _ in range(npairs)]
    tc = None
    if args.tc:
        b, _, i = args.tc.partition("+")
        tc = (round(float(b) * 1000), round(float(i or 0) * 1000))
        go_args, timeout = "", 0
    elif args.movetime:
        go_args, timeout = f"movetime {args.movetime}", args.movetime / 1000 * 3 + 5
    elif args.depth:
        go_args, timeout = f"depth {args.depth}", 600
    elif args.nodes:
        go_args, timeout = f"nodes {args.nodes}", 600
    else:
        sys.exit("one of --tc/--movetime/--depth/--nodes is required")
    results, lock = [], threading.Lock()
    done = set()
    gpath, ppath = out / "games.jsonl", out / "match.json"
    plan = fingerprint(args, (A, B))
    if args.resume and gpath.exists() and gpath.stat().st_size:
        old = json.loads(ppath.read_text()) if ppath.exists() else None
        if old != plan:
            what = ", ".join(k for k in plan if old.get(k) != plan[k]) if old else "unknown: no match.json"
            aside = next(p for p in (out / f"games.old{i}.jsonl" for i in range(1, 10**6)) if not p.exists())
            gpath.rename(aside)
            print(f"resume: other settings ({what}): the old games are in {aside.name}, starting again", flush=True)
    ppath.write_text(json.dumps(plan, indent=1) + "\n")
    if args.resume and gpath.exists():
        keep = []
        for line in gpath.read_text().splitlines():
            try:
                g = json.loads(line)
            except json.JSONDecodeError:
                continue
            i, a_red = g["pair"], g["red"] == A["name"]
            if i >= npairs or str(seeds[i]) != g["seed"] or (i, a_red) in done:
                continue
            done.add((i, a_red))
            results.append((i, a_red, g["result"] if a_red else 1 - g["result"]))
            keep.append(line)
        gpath.write_text("".join(l + "\n" for l in keep))
        print(f"resume: {len(keep)} games kept", flush=True)
    jobs = queue.Queue()
    for i, sd in enumerate(seeds):
        for a_red in (True, False):
            if (i, a_red) not in done:
                jobs.put((i, sd, a_red))
    games_file = gpath.open("a")
    void_file = (out / "void.jsonl").open("a")
    retries = {}
    t0 = time.time()

    stop = threading.Event()
    alpha, beta = args.sprt_alpha, 0.05
    bounds = (math.log(beta / (1 - alpha)), math.log((1 - beta) / alpha))
    decided = {}  # the SPRT decision that stopped the match; games still running then do not undo it
    dropped = []  # games without a result: an engine that does not start, or was killed from outside

    def decide():
        llr, npr = sprt_llr(results, *args.sprt, args.sprt_model)
        if llr <= bounds[0] or llr >= bounds[1]:
            stop.set()
            decided.update(result="H1" if llr >= bounds[1] else "H0", llr=llr, pairs=npr)
            print(f"SPRT {decided['result']} accepted: LLR {llr:.2f} after {npr} pairs", flush=True)

    if args.sprt and results:
        decide()  # a match stopped after its decision

    def worker():
        while not stop.is_set():
            try:
                i, sd, a_red = jobs.get_nowait()
            except queue.Empty:
                return
            truth = deal(sd)
            red, black = (A, B) if a_red else (B, A)
            try:
                res, reason, moves = play_game(rules, truth, red, black, go_args, args.hash, args.threads, timeout,
                                               args.scores, tc, args.ponder, args.random_plies, sd)
            except Exception as e:  # the harness, an engine that does not start or was killed from outside
                res, reason, moves = None, f"harness error: {e}", []
            if res is None:
                with lock:
                    void_file.write(json.dumps(dict(pair=i, seed=str(sd), red=red["name"], black=black["name"],
                                                    reason=reason, plies=len(moves), moves=moves)) + "\n")
                    void_file.flush()
                    retry = retries.get((i, a_red), 0) < 1
                    retries[(i, a_red)] = retries.get((i, a_red), 0) + 1
                    if not retry:
                        dropped.append((i, a_red))
                    print(f"void game pair {i} ({reason}){'; replaying' if retry else ''}", flush=True)
                if retry:
                    jobs.put((i, sd, a_red))
                continue
            sa = res if a_red else 1 - res
            with lock:
                results.append((i, a_red, sa))
                games_file.write(json.dumps(dict(pair=i, seed=str(sd), red=red["name"], black=black["name"],
                                                 result=res, reason=reason, plies=len(moves), moves=moves)) + "\n")
                games_file.flush()
                n = len(results)
                if args.sprt and not stop.is_set():
                    decide()
                if n % 10 == 0 or n == 2 * npairs:
                    s = summarize(results, A["name"], B["name"])
                    pe = s["pent"]
                    extra = f" pent {pe['elo']:+.0f} [{pe['elo_lo']:+.0f},{pe['elo_hi']:+.0f}] ({pe['pairs']} pairs)" if pe else ""
                    print(f"[{time.time()-t0:7.0f}s] {A['name']} vs {B['name']}: {n} games +{s['w']}={s['d']}-{s['l']} "
                          f"score {s['score']:.3f} elo {s['elo']:+.0f} [{s['elo_lo']:+.0f},{s['elo_hi']:+.0f}]{extra}", flush=True)

    threads = [threading.Thread(target=worker) for _ in range(args.concurrency)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    games_file.close()
    s = summarize(results, A["name"], B["name"])
    reasons, failures = {}, {A["name"]: 0, B["name"]: 0}
    for line in (out / "games.jsonl").open():
        g = json.loads(line)
        key = g["reason"].split(":")[0]
        reasons[key] = reasons.get(key, 0) + 1
        if key == "engine failure":
            failures[g["black"] if g["result"] == 1 else g["red"]] += 1
    s["reasons"] = reasons
    s["failures"] = failures   # crashes and missing answers, by engine: each one is a lost game
    s["void"] = len(dropped)   # games without a result, not counted
    if args.sprt:
        llr, npr = sprt_llr(results, *args.sprt, args.sprt_model)
        s["sprt"] = dict(elo0=args.sprt[0], elo1=args.sprt[1], model=args.sprt_model, alpha=alpha, beta=beta, llr=llr, pairs=npr,
                         result="H1" if llr >= bounds[1] else "H0" if llr <= bounds[0] else "inconclusive")
        if decided:
            s["sprt"].update(result=decided["result"], stop_llr=decided["llr"], stop_pairs=decided["pairs"])
    s["args"] = vars(args)
    (out / "summary.json").write_text(json.dumps(s, indent=2) + "\n")
    print(json.dumps(s, indent=2))
    for name, k in failures.items():
        if k:
            print(f"WARNING: {name} crashed or did not answer in {k} games (counted as losses)", flush=True)
    if dropped:
        print(f"WARNING: {len(dropped)} games have no result (void.jsonl)", flush=True)
    if not results:
        sys.exit("no game was played to its end")


if __name__ == "__main__":
    main()
