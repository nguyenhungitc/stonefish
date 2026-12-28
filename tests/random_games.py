#!/usr/bin/env python3
"""Plays random games of chaotic jieqi through UCI with searches along the way, to exercise the search (chance nodes of
reveals and of captures of face-down pieces) on sanitizer builds:

  python3 tests/random_games.py BIN [--games 8] [--seed 1] [--evalfile NET] [--nodes 3000]

Every move is a random legal move (`moves`); a face-down mover is revealed as a random piece of the urn, of either
colour, such that a king that stays hidden still has a face-down piece to be (read from the FEN of `d`), and the identity of a captured face-down piece is sent or not, at random (the
capturer saw it or not). Short searches (`go nodes N`, on one thread or two) run at random plies and at the end
of every game (a king taken, or --plies); their bestmove must be legal. The test fails if the engine ends, prints a sanitizer report or a
STONEFISH_VERIFY_LEGAL mismatch (build with -DSTONEFISH_VERIFY_LEGAL to have them), or refuses a position or a move. Python
standard library only.
"""
import argparse
import random
import re
import subprocess
import sys

ERRORS = re.compile(r"runtime error|AddressSanitizer|LeakSanitizer|mismatch|illegal move|bad fen|bad move|"
                    r"terminate called|Assertion")
FILES = "abcdefghi"


class EngineFailure(Exception):
    pass


class Engine:
    def __init__(self, binary, evalfile):
        self.p = subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, bufsize=1)
        self.history = []
        if evalfile:
            self.send(f"setoption name EvalFile value {evalfile}")
        self.send("isready")
        self.until("readyok")

    def send(self, cmd):
        self.history = (self.history + [cmd])[-8:]
        try:
            self.p.stdin.write(cmd + "\n")
            self.p.stdin.flush()
        except OSError as e:
            raise EngineFailure(f"cannot write to the engine ({e})")

    def until(self, prefix):
        lines = []
        while True:
            line = self.p.stdout.readline()
            if not line:
                raise EngineFailure("the engine ended:\n" + "".join(lines[-40:]))
            lines.append(line)
            if ERRORS.search(line) and not line.startswith("info string EvalFile"):
                lines += [self.p.stdout.readline() for _ in range(30)]
                raise EngineFailure("".join(lines[-50:]))
            if line.startswith(prefix):
                return lines

    def quit(self):
        try:
            self.send("quit")
            out, _ = self.p.communicate(timeout=60)
        except (OSError, EngineFailure):
            out = ""
        if ERRORS.search(out or "") or self.p.returncode:
            raise EngineFailure(f"at exit (code {self.p.returncode}):\n{out}")


def parse_fen(fen):
    board_text, _side, urns = fen.split()[:3]
    board = {}
    for i, row in enumerate(board_text.split("/")):
        f = 0
        for ch in row:
            if ch.isdigit():
                f += int(ch)
            else:
                board[FILES[f] + str(9 - i)] = ch
                f += 1
    return board, {letter: int(n) for letter, n in re.findall(r"([A-Za-z])(\d+)", urns)}


def draw(rng, urn, dark, letters, goes_on):
    """Random identities for the face-down mover and the captured piece of a move: a king that stays hidden still has a
    face-down piece to be. dark: face-down pieces on the board after the move. goes_on: the captured one is no king."""
    bag = [k for k, n in urn.items() for _ in range(n)]
    if len(bag) < len(letters):
        raise EngineFailure(f"{len(letters)} face-down pieces from the urn {urn}")
    for _ in range(100000):
        got = rng.sample(bag, len(letters))
        kings = sum(urn.get(k, 0) for k in "Kk") - sum(k in "Kk" for k in got)
        if kings <= dark and not (goes_on and "c" in letters and got[-1] in "Kk"):
            return got
    return None


def search(e, rng, nodes, legal):
    threads = rng.choice([1, 1, 2])
    e.send(f"setoption name Threads value {threads}")
    e.send(f"go nodes {nodes}")
    best = e.until("bestmove")[-1].split()[1]
    if best != "(none)" and best not in legal:
        raise EngineFailure(f"bestmove {best} is not a legal move ({' '.join(legal)})")
    return threads


def play(e, rng, nodes, max_plies):
    moves, searches = [], 0
    e.send("ucinewgame")
    for ply in range(max_plies):
        e.send("position startpos moves " + " ".join(moves) if moves else "position startpos")
        e.send("d")
        fen = next(l[4:].strip() for l in e.until("fen ") if l.startswith("fen "))
        e.send("moves")
        legal = e.until("moves")[-1].split()[1:]
        if rng.random() < 0.08:
            search(e, rng, nodes, legal)
            searches += 1
        if not legal:
            break
        board, urn = parse_fen(fen)
        # Random players take a king soon: most of the time this one does not, so that the games get long.
        spare = [m for m in legal if board.get(m[2:4]) not in ("K", "k")]
        hidden = sum(urn.get(k, 0) for k in "Kk")
        darks = sum(c in "Xx" for c in board.values())
        m = rng.choice(spare if spare and rng.random() < 0.8 else legal)
        victim = board.get(m[2:4])
        letters = "r" * (board.get(m[:2]) in ("X", "x")) + "c" * (victim in ("X", "x"))
        after = darks - len(letters)
        got = draw(rng, urn, after, letters, rng.random() < 0.8) or draw(rng, urn, after, letters, False)
        if got is None:
            raise EngineFailure(f"no identities for {m}: {fen}")
        token = m + "".join(got)
        if "c" in letters:
            if got[-1] in "Kk":
                victim = got[-1]  # the game is over
            elif rng.random() < 0.5 and hidden <= after:  # the side that moves next did not see what was taken
                token = token[:-1]
        moves.append(token)
        if victim in ("K", "k"):  # the game is over: the engine must say so, and not search
            e.send("position startpos moves " + " ".join(moves))
            e.send(f"go nodes {nodes}")
            if (best := e.until("bestmove")[-1].split()[1]) != "(none)":
                raise EngineFailure(f"bestmove {best} after a king was taken")
            return len(moves), searches + 1
    search(e, rng, nodes, legal)
    return len(moves), searches + 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("binary")
    ap.add_argument("--games", type=int, default=8)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--evalfile", help="the network (default: the engine's own)")
    ap.add_argument("--nodes", type=int, default=3000, help="nodes of each search")
    ap.add_argument("--plies", type=int, default=160, help="the longest game")
    args = ap.parse_args()
    rng = random.Random(args.seed)
    e = Engine(args.binary, args.evalfile)
    try:
        for g in range(args.games):
            plies, searches = play(e, rng, args.nodes, args.plies)
            print(f"game {g + 1}: {plies} plies, {searches} searches")
        e.quit()
    except EngineFailure as f:
        print("random_games: FAIL\n" + str(f) + "\nlast commands:\n  " + "\n  ".join(e.history))
        sys.exit(1)
    print(f"random_games: pass, {args.games} games (seed {args.seed})")


if __name__ == "__main__":
    main()
