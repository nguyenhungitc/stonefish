#!/usr/bin/env python3
"""The engine through UCI against docs/: python3 tests/chaotic_uci.py BIN

- every case of docs/test_cases.json and every sample game: after each move the engine's fen (`d`) and legal moves
  (`moves`) are those of docs/rules_reference.py, which decides when anything disagrees; refused moves are refused;
- the search knows how each of these games ends: the last move, searched alone (`searchmoves`), gets the value of the
  result: a mate for a captured king, a win or a loss for an offence, 0 for a draw;
- positions where the search has something to get wrong: a king that can be taken, no safe move (a move must still
  be given), the 80th quiet move that leaves the king open, the 10-move limit.

The engine refuses a pool with more kings than there are face-down pieces, which some cases ("artificial") have: they are
counted and left out. In chaotic/27 the letter of the last move leaves two hidden kings under one face-down piece; the
engine refuses that letter.
No network is needed. Python standard library only.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "docs"))
import rules_reference as ref  # noqa: E402

IMPOSSIBLE = "letters that leave a hidden king without a face-down piece"
TOO_MANY_KINGS = "bad fen: fewer face-down pieces than hidden kings"
# (what, fen, depth, moves allowed as the answer or None for any legal one, score)
SEARCHES = [
    ("the king can be taken", "3k5/9/9/9/9/9/9/9/9/3RK4 w - 0 1 0 0 e0 d9", 4, "d0d9", "mate 1"),
    ("facing kings: king takes king", "4k4/9/9/9/9/9/9/9/9/R3K4 w - 0 1 0 0 e0 e9", 4, "e0e9", "mate 1"),
    ("facing kings on a rank", "9/9/9/9/9/K7k/9/9/9/8R w - 0 1 0 0 a4 i4", 4, "a4i4 i0i4", "mate 1"),
    ("no safe move", "3k5/9/9/9/3r1r3/9/9/4p4/9/4K4 w - 0 50 0 0 e0 d9", 4, None, "mate -1"),
    ("the 80th quiet move comes before the capture of the king", "3k5/9/9/9/3r1r3/9/9/4p4/9/4K4 w - 79 50 0 0 e0 d9", 4, None,
     "cp 0"),
    ("bound to reveal or capture", "3k5/9/9/9/9/9/9/9/9/X3K3R w P1 0 30 10 0 e0 d9", 3, "a0a1 a0a2 a0a3 a0a4 a0a5 a0a6 a0a7 a0a8 "
     "a0a9 a0b0 a0c0 a0d0", None),
    ("fifteen face-up pieces on one side", "4k4/9/9/9/1RR6/1CC2NN2/1PPPPP3/1BB2AA2/9/4K4 w - 0 1 0 0 e0 e9", 3, None, None),
    # A captured face-down piece may be a king.
    ("the last face-down piece is the enemy king", "x8/9/9/9/9/9/9/9/9/R3K4 w R1k1 0 1 0 0 e0 -", 4, "a0a9", "mate 1"),
    ("the last face-down piece is the enemy king, taken with a check open", "x3r4/9/9/9/9/9/9/9/9/R3K4 w k1 0 1 0 0 e0 -", 4,
     "a0a9", "mate 1"),
    ("the last face-down piece is the own king", "x3k4/9/9/9/9/9/9/9/8p/R8 w K1 0 1 0 0 - e9", 4,
     "a0a1 a0a2 a0a3 a0a4 a0a5 a0a6 a0a7 a0a8 a0b0 a0c0 a0d0 a0e0 a0f0 a0g0 a0h0 a0i0", None),
    ("mated in one unless a face-down piece is the enemy king", "x3x4/9/9/9/3r1r3/9/R8/4p4/9/4K4 w P1k1 0 50 0 0 e0 -", 4, "a3a9",
     None),
    # Both kings under the last two face-down pieces: taking one wins or loses, evenly.
    ("two pieces, two kings", "x3x4/9/9/9/9/9/9/9/9/R3R4 w K1k1 0 1 0 0 - -", 1, None, None),
]


class Engine:
    def __init__(self, binary):
        self.p = subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)

    def ask(self, *commands):
        for c in (*commands, "isready"):
            self.p.stdin.write(c + "\n")
        self.p.stdin.flush()
        lines = []
        while (line := self.p.stdout.readline().rstrip("\n")) != "readyok":
            if not line and self.p.poll() is not None:
                sys.exit(f"chaotic_uci: the engine ended after {commands}")
            lines.append(line)
        return lines

    def search(self, depth, searchmoves=""):
        self.p.stdin.write(f"go depth {depth}{' searchmoves ' + searchmoves if searchmoves else ''}\n")
        self.p.stdin.flush()
        score = None
        while not (line := self.p.stdout.readline()).startswith("bestmove"):
            if not line:
                sys.exit("chaotic_uci: the engine ended during a search")
            if m := re.search(r" score (\w+ -?\d+) ", line):
                score = m[1]
        return line.split()[1], score


def names(moves):
    return sorted(ref.name_of(a) + ref.name_of(b) for a, b in moves)


def line(engine, fen, moves, rejected=False):
    """None, or what is wrong. The game may go on after its end in the engine: only the ends are left out."""
    game = ref.Game(fen)
    start = "startpos" if fen is None else f"fen {fen}"
    out = engine.ask(f"position {start}")
    if any(TOO_MANY_KINGS in l for l in out):
        return TOO_MANY_KINGS
    for i, move in enumerate(moves):
        before = f"position {start} moves {' '.join(moves[:i])}"
        accepted = game.play(move)
        out = engine.ask(f"position {start} moves {' '.join(moves[:i + 1])}", "d", "moves")
        refused = any("bad move" in l for l in out)
        if any("must be a hidden king" in l for l in out):
            return IMPOSSIBLE
        # The engine is a player: it may not have seen a captured piece, which the full record has to name.
        unseen = not accepted and not refused and len(move) - 4 < sum(map(ref.is_dark, (
            game.cells[ref.sq_of(move[:2])], game.cells[ref.sq_of(move[2:4])])))
        if refused == bool(accepted) and not unseen:
            return f"{move} {'accepted' if accepted else 'refused'} by the reference only"
        if not accepted:
            return None if rejected else f"{move} is refused"
        held = next(l[4:] for l in out if l.startswith("fen "))
        if held != game.fen():
            return f"after {move}: {held}, expected {game.fen()}"
        if not game.outcome and sorted(out[-1].split()[1:]) != names(game.legal_moves()):
            return f"after {move}: other legal moves"
        if game.outcome:
            winner, reason = game.outcome
            me = 1 if game.red is False else 2  # who just moved
            engine.ask(before)
            best, score = engine.search(2, move[:4])
            taken = "king-captured" in reason and len(move) > 4  # a hidden king: the search cannot know it
            want = (score if taken else "mate 1" if reason in ("king-captured", "stalemate") else "cp 0" if winner is None else
                    "cp 20000" if winner == me else "cp -20000")
            if best != move[:4] or score != want:
                return f"{move} ends the game ({winner}, {reason}): searched as {score}, expected {want}"
            return None
    return "the last move should have been refused" if rejected else None


def main():
    ARTIFICIAL = sum(1 for c in json.loads((ROOT / "docs/test_cases.json").read_text(encoding="utf-8")) if c.get("artificial"))
    engine, failures, total, left_out = Engine(sys.argv[1]), [], 0, []
    for case in json.loads((ROOT / "docs/test_cases.json").read_text(encoding="utf-8")):
        if case.get("kind", "line") != "line":
            continue
        total += 1
        why = line(engine, case.get("fen"), case["moves"].split() * case.get("times", 1), "rejected" in case)
        if why == TOO_MANY_KINGS:
            left_out.append(case["name"])
        elif why and (why, case["name"]) != (IMPOSSIBLE, "27"):
            failures.append(f"{case['name']}: {why}")
    games = 0
    for i, text in enumerate((ROOT / "docs/sample_games.jsonl").read_text(encoding="utf-8").splitlines(), 1):
        game = json.loads(text)
        games += 1
        if why := line(engine, game["start"], game["moves"].split()):
            failures.append(f"sample game {i}: {why}")
    print(f"cases {total}, sample games {games}; more hidden kings than face-down pieces, left out: {len(left_out)}")
    if len(left_out) != ARTIFICIAL:
        failures.append(f"left out: {left_out}")

    for what, fen, depth, answers, score in SEARCHES:
        out = engine.ask(f"position fen {fen}", "moves")
        if any("bad fen" in l for l in out):
            failures.append(f"{what}: {out}")
            continue
        legal = names(ref.Game(fen).legal_moves())
        best, got = engine.search(depth)
        ok = best in (answers.split() if answers else legal) and best in legal and (score is None or got == score)
        print(f"{'ok  ' if ok else 'FAIL'} {what}: {best} {got}")
        if not ok:
            failures.append(what)
    out = engine.ask("position startpos", *(f"perft {d}" for d in (1, 2, 3)))
    if [l.split()[2] for l in out if l.startswith("perft")] != ["50", "2488", "119536"]:
        failures.append(f"perft: {out}")

    engine.p.stdin.write("quit\n")
    engine.p.stdin.flush()
    if engine.p.wait(30):
        failures.append(f"exit code {engine.p.returncode}")
    for why in failures[:20]:
        print("FAIL", why)
    print(f"chaotic_uci: {len(failures)} failures")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
