#!/usr/bin/env python3
"""Checks the C++ referee of chaotic jieqi (tools/native/stonefish) against docs/rules_reference.py, which decides:

  python3 tests/stonefish_referee.py [LIBRARY] [--games 1000] [--loops 20000] [--boards 10000] [--seed 1] [--jobs 4]

  - docs/test_cases.json and docs/sample_games.jsonl;
  - perft with every face-down piece as the piece of its start square: 50 / 2,488 / 119,536;
  - refused FENs and moves;
  - random games, half of them quiet and repetitive: the same legal moves, state and four FENs at every move, the
    same records for every viewer, and refused moves refused by both;
  - repeated loops from random positions: the same verdict. Every ending of repetition must occur, for both sides;
  - random boards: the same threatened pieces under the chase rule.

LIBRARY defaults to STONEFISH_NATIVE_LIBRARY or build/lib. Python standard library only.
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "docs")]
import rules_reference as ref  # noqa: E402
from stonefish.referee import StonefishGame, StonefishRules, RefereeError, Verdict, Viewer  # noqa: E402

VIEWERS = (("all", Viewer.REFEREE), (1, Viewer.RED), (2, Viewer.BLACK), (None, Viewer.SPECTATOR))
START = ref.START
KINGS = "4k4/9/9/9/9/9/9/9/9/4K4 w - 0 1 0 0 e0 e9"
BAD_FENS = {
    "empty": "",
    "eight fields": START.rsplit(" ", 1)[0],
    "ten fields": START + " 0",
    "nine ranks": START.replace("/9/9/", "/9/", 1),
    "short rank": START.replace("/1X5X1/", "/1X5X/"),
    "long rank": START.replace("/1X5X1/", "/1X5X2/"),
    "unknown letter": START.replace("XXXXX", "XXXQX"),
    "king neither on the board nor in the pool": START.replace("K1", ""),
    "king on the board and in the pool": START.replace("/9/XXXX", "/4K4/XXXX")[:-3] + "e1 -",
    "two kings on the board": KINGS.replace("4K4", "3KK4"),
    "king without its reveal square": KINGS.replace("e0", "-"),
    "reveal square without its king": START[:-3] + "e1 -",
    "king out of its palace": KINGS.replace("e0", "e3"),
    "bad reveal square": KINGS.replace("e0", "j0"),
    "long reveal square": KINGS.replace("e0", "e01"),
    "face-down piece off its start square": START.replace("xxxxxxxxx/9/", "xxxxxxxxx/x8/"),
    "side": START.replace(" w ", " r "),
    "pool letter": START.replace("R2A2", "R2X1"),
    "pool count": START.replace("R2A2", "R0A2"),
    "pool kind twice": START.replace("R2A2", "R1R1"),
    "pool too small": START.replace("R2A2", "R1A2"),
    "too many of a kind": START.replace("R2A2", "R3A2"),
    "two kings in the pool": START.replace("K1", "K2"),
    "quiet counter": START.replace(" 0 1 0 0", " 81 1 0 0"),
    "move number": START.replace(" 0 1 0 0", " 0 0 0 0"),
    "own counter": START.replace(" 0 1 0 0", " 0 1 11 0"),
    "negative counter": START.replace(" 0 1 0 0", " 0 1 -1 0"),
    "counter without face-down pieces": KINGS.replace("- 0 1 0 0", "- 0 1 1 0"),
}


def compare(rules_game, g):
    """What differs between the C++ game and the reference game, or None."""
    legal = sorted(ref.name_of(a) + ref.name_of(b) for a, b in g.legal_moves())
    if sorted(rules_game.legal_moves()) != legal:
        return f"legal moves {sorted(rules_game.legal_moves())}, expected {legal}"
    s = rules_game.state()
    got = (s.red_to_move, s.outcome, s.quiet, list(s.own_quiet), s.check, s.mover_exposed, s.plies)
    want = (g.red, g.outcome, g.quiet, g.own_quiet, ref.attacked_king(g.cells, g.red, g.homes),
            ref.attacked_king(g.cells, not g.red, g.homes), len(g.moves))
    if got != want:
        return f"state {got}, expected {want}"
    for theirs, ours in VIEWERS:
        if rules_game.fen(ours) != g.fen(theirs):
            return f"FEN of {ours.name} {rules_game.fen(ours)}, expected {g.fen(theirs)}"
        ply = len(g.moves) - 1  # move_for() has no view of the referee, who sees every letter
        if g.moves and rules_game.record(ply, ours) != (g.moves[ply] if theirs == "all" else g.move_for(ply, theirs)):
            return f"record of {ours.name}"
    return None


def play_both(rules, fen, moves):
    """Play a line in both; (difference or None, reference game, whether the last move was accepted)."""
    g, accepted = ref.Game(fen), True
    with StonefishGame(rules, fen) as game:
        for i, move in enumerate([None] + moves):
            if move is not None:
                accepted = g.play(move)
                if (game.play(move) is Verdict.ACCEPTED) != accepted:
                    return f"move {i} ({move}): accepted by one side only", g, accepted
            if why := compare(game, g):
                return f"after move {i} ({move}): {why}", g, accepted
    return None, g, accepted


def documents(rules):
    failures, total = [], 0
    for case in json.loads((ROOT / "docs/test_cases.json").read_text(encoding="utf-8")):
        total += 1
        if case.get("kind") == "threats":
            homes = [-1 if h == "-" else ref.sq_of(h) for h in case["homes"]]
            got = sorted(map(ref.name_of, rules.threats(ref.parse_board(case["board"]), case["side"] == "w", homes)))
            if got != case["threats"]:
                failures.append(f"case {case['name']}: threats {got}")
            continue
        why, g, accepted = play_both(rules, case.get("fen"), case["moves"].split() * case.get("times", 1))
        why = why or ref.run_case(case)  # the reference against the file; play_both: C++ against the reference
        if not why and accepted == bool(case.get("rejected")):
            why = "the last move should have been " + ("refused" if accepted else "accepted")
        if why:
            failures.append(f"case {case['name']}: {why}")
    for i, line in enumerate((ROOT / "docs/sample_games.jsonl").read_text(encoding="utf-8").splitlines(), 1):
        total += 1
        game = json.loads(line)
        with StonefishGame(rules, game["start"]) as g:  # straight against the file, without the reference
            for move, legal in zip(game["moves"].split(), game["legal"]):
                if len(g.legal_moves()) != legal or g.play(move) is not Verdict.ACCEPTED:
                    failures.append(f"sample game {i}: {move}")
                    break
            outcome = g.state().outcome
            if (list(outcome) if outcome else None) != game["outcome"]:
                failures.append(f"sample game {i}: outcome {outcome}")
            if [g.fen(v) for _, v in VIEWERS] != game["final"]:
                failures.append(f"sample game {i}: final FENs")
    return total, failures


def refusals(rules):
    failures = []
    for name, fen in BAD_FENS.items():
        try:
            StonefishGame(rules, fen).close()
            failures.append(f"FEN accepted: {name}")
        except RefereeError:
            pass
    with StonefishGame(rules) as g:
        for text, verdict in (("", Verdict.BAD_TEXT), ("a0", Verdict.BAD_TEXT), ("a0a1RRR", Verdict.BAD_TEXT),
                              ("j0a1R", Verdict.BAD_TEXT), ("a0a:R", Verdict.BAD_TEXT), ("é0a1", Verdict.BAD_TEXT),
                              ("a0a1", Verdict.BAD_LETTERS), ("a0a1RR", Verdict.BAD_LETTERS),
                              ("a0a1Q", Verdict.BAD_LETTERS), ("a0a1X", Verdict.BAD_LETTERS),
                              ("a0a1.", Verdict.BAD_LETTERS), ("e0e2R", Verdict.ILLEGAL_MOVE),
                              ("a0a0R", Verdict.ILLEGAL_MOVE), ("a9a8R", Verdict.ILLEGAL_MOVE)):
            if (got := g.play(text)) is not verdict:
                failures.append(f"move {text!r}: {got.name}, expected {verdict.name}")
        if g.fen(Viewer.REFEREE) != START:
            failures.append("a refused move changed the game")
    return len(BAD_FENS) + 14, failures


def draw(rng, g, move):
    """The move with letters drawn from the pool, as the server does."""
    pool = [letter for letter, n in g.pool.items() for _ in range(n)]
    n = ref.is_dark(g.cells[move[0]]) + ref.is_dark(g.cells[move[1]])
    return ref.name_of(move[0]) + ref.name_of(move[1]) + "".join(rng.sample(pool, n))


def random_board(rng, pieces):
    """Face-down pieces on start squares and face-up ones anywhere, the kings revealed or not; also the squares where
    the kings were revealed and the pieces not on the board."""
    cells, homes = ["."] * 90, [-1, -1]
    for side, letter in enumerate("Kk"):
        if rng.random() < 0.7:  # revealed anywhere, and still in its palace
            homes[side] = rng.randrange(90)
            cells[rng.choice([s for s in range(90) if cells[s] == "." and
                              ref.in_palace(s % 9, s // 9, side == 0, homes)])] = letter
    bag = [c for c in "RRAACCPPPPPNNBB" + "rraaccpppppnnbb"]
    rng.shuffle(bag)
    dark_share = rng.choice((0, 0.3, 0.6))
    dark = 0
    hidden = homes.count(-1)
    for i in range(pieces + hidden):
        s = rng.randrange(90)
        if i < hidden:  # a hidden king needs a face-down piece
            s = rng.choice([s for s in range(90) if cells[s] == "." and ref.origin_role(s, s < 45)])
        if cells[s] != ".":
            continue
        red = s < 45
        if (i < hidden or rng.random() < dark_share) and ref.origin_role(s, red):
            cells[s] = "X" if red else "x"
            dark += 1
        elif bag and len(bag) + hidden > dark:
            cells[s] = bag.pop()
    bag += [letter for letter, home in zip("Kk", homes) if home < 0]
    return "".join(cells), Counter(bag), tuple(homes)


def write_homes(homes):
    return " ".join("-" if h < 0 else ref.name_of(h) for h in homes)


def random_fen(rng):
    while True:
        cells, bag, homes = random_board(rng, rng.randint(2, 14))
        turn = rng.choice("wb")
        if sum(map(ref.is_dark, cells)) <= sum(bag.values()) and ref.pseudo_moves(cells, turn == "w", homes):
            break
    own = [rng.choice((0, 0, 5, 8, 9, 10)) if x in cells else 0 for x in "Xx"]
    return (f"{ref.write_board(cells)} {turn} {ref.write_pool(bag)} {rng.choice((0, 0, 30, 70, 78))} "
            f"{rng.randint(1, 60)} {own[0]} {own[1]} {write_homes(homes)}")


def random_games(rules, rng, count, tally):
    for n in range(count):
        repetitive = n % 2 == 1
        fen = random_fen(rng) if repetitive else None
        g, last = ref.Game(fen), {}
        with StonefishGame(rules, fen) as game:
            while not g.outcome:
                if why := compare(game, g):
                    return f"random game from {fen}, {' '.join(g.moves)}: {why}"
                a, b = rng.randrange(90), rng.randrange(90)
                junk = ref.name_of(a) + ref.name_of(b) + "".join(rng.choices("RACPNBKracpnbk", k=rng.randrange(3)))
                moves = g.legal_moves()
                if (a, b) not in moves and game.play(junk) is Verdict.ACCEPTED:
                    return f"random game from {fen}, {' '.join(g.moves)}: {junk} accepted"
                quiet = [m for m in moves if not g.progresses(m)]
                back = last.get(g.red)
                if repetitive and back in quiet and rng.random() < 0.7:
                    move = back
                elif repetitive and quiet and rng.random() < 0.9:
                    move = rng.choice(quiet)
                else:
                    move = rng.choice(moves)
                last[g.red] = move[::-1]
                text = draw(rng, g, move)
                if not g.play(text) or game.play(text) is not Verdict.ACCEPTED:
                    return f"random game from {fen}, {' '.join(g.moves)}: {text} refused"
                tally["moves"] += 1
            if why := compare(game, g):
                return f"random game from {fen}, {' '.join(g.moves)}: {why}"
        tally[g.outcome] += 1
    return None


def loops(rules, rng, count, tally):
    """a b a' b' twice makes a third occurrence. Moves that threaten something are preferred, to reach every verdict."""
    played = 0
    while played < count:
        fen = random_fen(rng)
        fields = fen.split()
        fields[3], fields[5], fields[6] = "0", "0", "0"
        fen = " ".join(fields)
        g = ref.Game(fen)
        cells, red, homes = g.cells, g.red, g.homes
        firsts = [m for m in g.legal_moves() if not g.progresses(m) and
                  m[::-1] in ref.pseudo_moves(ref.moved(cells, *m), red, homes)]
        rng.shuffle(firsts)
        keen = [m for m in firsts if ref.attacked_king(ref.moved(cells, *m), not red, homes) or
                rules.threats(ref.moved(cells, *m), red, homes)]
        for a in keen[:3] + firsts[:1]:
            after = ref.moved(cells, *a)
            replies = [m for m in ref.pseudo_moves(after, not red, homes) if after[m[0]] not in "Xx" and
                       after[m[1]] == "." and m[::-1] in ref.pseudo_moves(ref.moved(after, *m), not red, homes)]
            threatened = rules.threats(after, red, homes)
            wanted = [m for m in replies if m[0] in threatened or after[m[0]] in "Kk"]
            if not replies:
                continue
            b = rng.choice(wanted or replies)
            line = [ref.name_of(m[0]) + ref.name_of(m[1]) for m in (a, b, a[::-1], b[::-1])] * 2
            if rng.random() < 0.5:  # begin the loop at the other side's move
                line = line[1:] + line[:1]
                first = ref.moved(cells, *a)
                fields[0], fields[1] = ref.write_board(first), "b" if red else "w"
            start = " ".join(fields)
            fields[0], fields[1] = fen.split()[:2]
            g = ref.Game(start)
            with StonefishGame(rules, start) as game:
                for move in line:
                    accepted = g.play(move)
                    if (game.play(move) is Verdict.ACCEPTED) != accepted:
                        return f"loop {start} {' '.join(line)}: {move} accepted by one side only"
                    if game.state().outcome != g.outcome:
                        return f"loop {start} {' '.join(line)}: {game.state().outcome}, expected {g.outcome}"
                    if not accepted or g.outcome:
                        break
            tally[g.outcome] += 1
            played += 1
    return None


def boards(rules, rng, count, tally):
    for _ in range(count):
        cells, _, homes = random_board(rng, rng.randint(4, 32))
        for red in (True, False):
            want, got = ref.threats(cells, red, homes), rules.threats(cells, red, homes)
            if got != want:
                names = [sorted(map(ref.name_of, x)) for x in (got, want)]
                return f"threats of {'Red' if red else 'Black'} on {ref.write_board(cells)} {write_homes(homes)}: {names[0]}, expected {names[1]}"
            tally["threats"] += len(want)
    return None


def work(task):
    kind, library, seed, count = task
    tally = Counter()
    why = globals()[kind](StonefishRules(library), random.Random(f"{kind}-{seed}"), count, tally)
    return kind, count, why, tally


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("library", nargs="?")
    p.add_argument("--games", type=int, default=1000)
    p.add_argument("--loops", type=int, default=20000)
    p.add_argument("--boards", type=int, default=10000)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--jobs", type=int, default=4)
    args = p.parse_args()
    rules, failures = StonefishRules(args.library), []

    for name, check in (("cases and sample games", documents), ("refused FENs and moves", refusals)):
        total, bad = check(rules)
        print(f"{name}: {total}, {len(bad)} failed")
        failures += bad
    with StonefishGame(rules) as g:
        perft = [g.perft(d) for d in (1, 2, 3)]
    print("perft", *perft)
    if perft != [50, 2488, 119536]:
        failures.append(f"perft {perft}")

    pieces = 4 * args.jobs  # small tasks, so that the processes finish together
    tasks = [(kind, args.library, f"{args.seed}-{i}", (total + i) // pieces)
             for kind, total in (("random_games", args.games), ("loops", args.loops), ("boards", args.boards))
             for i in range(pieces)]
    done, tallies = Counter(), {}
    with ProcessPoolExecutor(args.jobs) as pool:
        for kind, count, why, tally in pool.map(work, tasks):
            done[kind] += count
            tallies.setdefault(kind, Counter()).update(tally)
            if why:
                failures.append(why)
    for kind, tally in tallies.items():
        print(f"{kind}: {done[kind]};", ", ".join(f"{k}: {v}" for k, v in sorted(tally.items(), key=lambda x: str(x[0]))))
    if args.games >= 200:
        for reason in ("king-captured", "own-king-captured"):
            for winner in (1, 2):
                if not tallies["random_games"][(winner, reason)]:
                    failures.append(f"no game ended with {reason} for winner {winner}: the test is too weak")
    if args.loops >= 4000:
        for reason in ("perpetual-check", "perpetual-chase", "repetition-loss"):
            for winner in (1, 2):
                if not tallies["loops"][(winner, reason)]:
                    failures.append(f"no loop ended with {reason} for winner {winner}: the test is too weak")

    for why in failures[:20]:
        print("FAIL", why)
    print(f"{len(failures)} failures")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
