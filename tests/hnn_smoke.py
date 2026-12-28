#!/usr/bin/env python3
"""Smoke test of the HNN evaluator (src/hnn/): writes a small net of pseudo-random weights in the raw STONENN1
format, loads it and compares the static evaluation of the positions of one game with reference values for the
same file, computed by train/hnn_ref.py. Then the same with palace inputs
(input scheme 1), and with these and threat features (a STONETH1 trailer of 64 lanes). With --print the values are printed instead of
checked.

    python3 tests/hnn_smoke.py build/stonefish
"""
import os
import struct
import subprocess
import sys
import tempfile

W, NFEAT, PALACES = 128, 1440 + 32, 2 * 56  # FT width, inputs without and of the palaces

# A game of 70 random moves in which both kings are turned over, as the tokens of an observer who sees every reveal.
TOKENS = ("h2h5a i9i7k b2b6p b7b0nP i0i3Rr b6b5 a0b0b b5b4 i3i5 i6i5b c0e2c h5i6 g0e2B f9e8N e8f6 b4a4 a3a4A h9g7a "
          "c3c4C e9e8p e2g0 g7f6 c4c1 e6e5p c1d1 f6e7 d1g1 h7h2K d0e1N e7f8 e1c0 a9a7c g1a1 a7a4 h2g2 c9a7P a1g1 "
          "a6a5p g2h2 a4a7 g1h1 a7a8 e0f0rP f0c0 h1c1 i7i8 c1c4 c0c3 c4b4 e8e7 g3g4P c6c5n b4e4 c3c4 h2i2 i5g3 e4f4 "
          "a8a7 i2i3 c4b4 g0e2 b4f4 g4g5 f4f0 h0i2R g6g5B g5e7 f0g0 e3e4P a7d7").split()

# Evaluations of the start position and of the position after each token, side to move's view.
# They are those of train/hnn_ref.py.
# (EXPECTED, at the end of the file.)


def lcg(seed):
    x = seed
    while True:
        x = (x * 6364136223846793005 + 1442695040888963407) & 0xFFFFFFFFFFFFFFFF
        yield x >> 33


THR_DIMS, THR_WT, THR_BLOCK = 91687, 64, 1009


def write_net(path, palaces=False, threats=False):
    nfeat = NFEAT + (PALACES if palaces else 0)
    g = lcg(20261031)

    def ints(n, lo, hi):
        span = hi - lo + 1
        return [lo + next(g) % span for _ in range(n)]

    with open(path, "wb") as f:
        f.write(b"STONENN1" + struct.pack("<8I", 1, W, nfeat, int(palaces), 16, 16, 16, 32))
        f.write(struct.pack(f"<{W}h", *ints(W, -30, 119)))
        for _ in range(nfeat):
            f.write(struct.pack(f"<{W}h", *ints(W, -24, 24)))
        f.write(struct.pack(f"<{nfeat * 16}i", *ints(nfeat * 16, -3000, 3000)))
        for _ in range(16):
            f.write(struct.pack("<16i", *ints(16, -4000, 4000)))
            f.write(struct.pack(f"<{W * 16}b", *ints(W * 16, -40, 40)))
            f.write(struct.pack("<32i", *ints(32, -3000, 3000)))
            f.write(struct.pack("<1024b", *ints(1024, -50, 50)))
            f.write(struct.pack("<i", *ints(1, -3000, 3000)))
            f.write(struct.pack("<32b", *ints(32, -80, 80)))
        if threats:  # a block of pseudo-random rows repeated (THR_BLOCK is prime: each row starts elsewhere in it)
            g = lcg(20261201)
            block = bytes((next(g) % 25 - 12) & 0xFF for _ in range(THR_BLOCK))
            n = THR_DIMS * THR_WT
            f.write(b"STONETH1" + struct.pack("<4I", THR_DIMS, THR_WT, 0, 0) + (block * (n // THR_BLOCK + 1))[:n])


def evals(engine, net):
    cmds = [f"setoption name EvalFile value {net}"]
    for k in range(len(TOKENS) + 1):
        cmds += ["position startpos" + (" moves " + " ".join(TOKENS[:k]) if k else ""), "eval"]
    out = subprocess.run([engine], input="\n".join(cmds + ["quit"]) + "\n", capture_output=True, text=True).stdout
    if "EvalFile load failed" in out or "bad move" in out:
        sys.exit("hnn_smoke: " + [l for l in out.splitlines() if "failed" in l or "bad move" in l][0])
    return [int(l.split(" eval ")[1]) for l in out.splitlines() if l.startswith("classical ")]


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    total = 0
    for name, palaces, threats, expected in (("plain", False, False, EXPECTED), ("palaces", True, False, EXPECTED_PALACES),
                                             ("palaces and threats", True, True, EXPECTED_THREATS)):
        with tempfile.TemporaryDirectory() as d:
            net = os.path.join(d, "smoke.hnn")
            write_net(net, palaces, threats)
            got = evals(sys.argv[1], net)
        if "--print" in sys.argv:
            print(name, got)
            continue
        bad = [(k, e, g) for k, (e, g) in enumerate(zip(expected, got)) if e != g]
        if len(got) != len(expected) or bad:
            sys.exit(f"hnn_smoke: FAIL ({name}), {len(got)} values, {len(bad)} differ; "
                     f"first (ply, expected, got): {bad[:3]}")
        total += len(got)
    if "--print" not in sys.argv:
        print(f"hnn_smoke: pass, {total} evaluations equal to the reference values (plain, with palaces, with palaces and threat features)")


EXPECTED = [
    277, -360, -1083, -1106, -1351, -981, -331, -162, -379, -101, 1965, 2100, 2518, 2428, 1893, 1187, 2458,
    1753, 1231, 833, 1703, -59, 2131, 1136, 2474, 575, 2881, 1476, 2433, 65, 3166, -1570, 3606, 565, 2534,
    3697, 1601, 3213, 361, 3984, 315, 5353, 963, 5727, 701, 4734, 1055, 4306, 2244, 4304, 1579, 4358, 1802,
    4145, 1833, 4247, 987, 4756, 864, 4474, 1609, 4573, 1560, 1175, 1181, 987, 896, 1299, 787, 2204, 2600,
]

# The same with the palace inputs.
EXPECTED_PALACES = [
    -1710, -1944, -1663, -2585, -2915, -2578, -2555, -2915, -1417, -2814, 159, 1447, -1557, 1212, -515, 1136, -618,
    1499, -1599, 1361, -941, 877, 257, 215, 298, 990, 328, 1065, 322, -75, 717, 586, -999, 1826, -1710, -2595,
    -1766, -2558, -1883, -1265, -2017, -1618, -2485, -1627, -793, -1687, -446, -2678, -1879, -2376, -1634, -2734,
    -1073, -2452, -1194, -2311, -1727, -2318, -678, -1951, -1382, -2215, -800, -314, 204, -516, -110, 1009, -85,
    2105, -1319,
]

# The same with the palace inputs and the threat features.
EXPECTED_THREATS = [
    -1851, -2193, -1939, -3213, -3366, -2409, -2624, -3154, -1798, -2579, 973, 1345, -1051, 1569, 283, 1549, 82,
    1885, -772, 1691, -619, 1435, 180, 510, 266, 699, -74, 796, -260, -483, 766, 602, -756, 1807, -1911, -2387,
    -1171, -2550, -2253, -559, -1856, -1469, -2871, -1543, -1132, -1504, -1095, -2190, -1677, -2084, -1859, -2559,
    -1138, -2215, -825, -2047, -728, -2220, -250, -1791, -1079, -2079, -374, -151, 191, -582, -303, 21, -430, 1528,
    -1470,
]

if __name__ == "__main__":
    main()
