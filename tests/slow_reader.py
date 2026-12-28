#!/usr/bin/env python3
"""The engine must print every line once, whole, also to a reader that is slower than the search:

  python3 tests/slow_reader.py BIN [--rounds N]

The pipe is made small and left unread until the search blocks in the middle of its output; then empty commands arrive.
Reading a command must not write the buffer of the blocked thread again: a `bestmove` printed twice is taken for the
answer to the next `go`. Python standard library only (the small pipe is Linux only; elsewhere the test is weaker).
"""
import argparse
import collections
import re
import subprocess
import sys
import time

SEARCH = re.compile(r"info depth \d+ .* pv( [a-i]\d[a-i]\d)+|bestmove [a-i]\d[a-i]\d( ponder [a-i]\d[a-i]\d)?")
OTHER = ("stonefish", "id ", "info string")


def session(binary):
    p = subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
    try:
        import fcntl
        fcntl.fcntl(p.stdout, fcntl.F_SETPIPE_SZ, 4096)
    except (ImportError, AttributeError, OSError):
        pass
    p.stdin.write(b"setoption name MultiPV value 40\ngo depth 5\n")
    time.sleep(0.2)
    for _ in range(3):
        p.stdin.write(b"\n")
        time.sleep(0.03)
    out = b""
    while b"bestmove" not in out:
        part = p.stdout.read(4096)
        if not part:
            break
        out += part
    p.stdin.write(b"quit\n")
    out += p.stdout.read()
    p.wait(30)
    lines = out.decode().splitlines()
    broken = [l for l in lines if not SEARCH.fullmatch(l) and not l.startswith(OTHER)]
    twice = [l for l, n in collections.Counter(lines).items() if n > 1]
    answers = sum(l.startswith("bestmove") for l in lines)
    return broken or twice or (answers != 1 and [f"{answers} bestmoves"]), len(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("binary")
    ap.add_argument("--rounds", type=int, default=4)
    args = ap.parse_args()
    for i in range(args.rounds):
        wrong, lines = session(args.binary)
        if wrong:
            sys.exit(f"slow_reader: FAIL, round {i + 1}: " + " | ".join(wrong[:3]))
    print(f"slow_reader: pass, {args.rounds} rounds, {lines} lines in the last")


if __name__ == "__main__":
    main()
