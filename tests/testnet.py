#!/usr/bin/env python3
"""The test network: a fixed HNN net (raw CHAOTNN1, width 256, the standard head) made from
a seeded generator, so that the bench signature does not depend on the published network.
Its PSQT holds piece values and its other weights are small pseudo-random integers: it plays like a material
counter with noise, which is enough to exercise every part of the evaluator and the search.

    python3 tests/testnet.py OUT.hnn             # writes the net and prints its sha256
    python3 tests/testnet.py OUT.hnn --threats   # with palace inputs and threat features

With --threats the net also has the palace inputs (input scheme 1) and the threat input features (src/hnn/threats.h): 91,687 int8 rows of 96 lanes, small
pseudo-random values (a fixed block repeated, so that the file is quick to make). 96 lanes, not a multiple of 64 or
128, also exercise the partial lane blocks of the AVX2 and AVX-512 kernels.

Python 3 standard library only. The files are always the same (TESTNET_SHA256, TESTNET_THREATS_SHA256).
"""
import hashlib
import struct
import sys

W, PIECES, URNS, PALACES = 256, 16 * 90, 32, 2 * 56
L1, L2, L2IN, NST = 16, 32, 32, 16
VALUES = {2: 943, 3: 438, 4: 168, 5: 190, 6: 491, 7: 101, 8: 330}  # R N B A C P (as the trainer starts), face-down
TESTNET_SHA256 = "f3e17b0d2b6d9bc28f132f3ae6f8bad2e21ea86b378be2b0543e5881bff2f29c"
THR_DIMS, THR_WT, THR_BLOCK = 91687, 96, 997
TESTNET_THREATS_SHA256 = "379e9781081efd1837b0bdfff8fcc118ccdf958c3247ad51555fdd27e199db18"


def lcg(seed):
    x = seed
    while True:
        x = (x * 6364136223846793005 + 1442695040888963407) & 0xFFFFFFFFFFFFFFFF
        yield x >> 33


def build(palaces=False):
    nfeat = PIECES + URNS + (PALACES if palaces else 0)
    g = lcg(20261111)

    def ints(n, lo, hi):
        span = hi - lo + 1
        return [lo + next(g) % span for _ in range(n)]

    out = [b"CHAOTNN1", struct.pack("<8I", 1, W, nfeat, int(palaces), 16, NST, L1, L2)]
    out.append(struct.pack(f"<{W}h", *ints(W, -20, 100)))
    out.append(struct.pack(f"<{nfeat * W}h", *ints(nfeat * W, -12, 12)))
    psqt = []
    for f in range(nfeat):
        kind = f // 90 if f < PIECES else -1   # 0..15: own K R N B A C P D, then the opponent's
        v = VALUES.get(kind % 8 + 1, 0) if kind >= 0 else 0
        v = -v if kind >= 8 else v
        noise = ints(16, -40, 40)
        psqt += [16 * v + n for n in noise]
    out.append(struct.pack(f"<{nfeat * 16}i", *psqt))
    for _ in range(NST):
        out.append(struct.pack(f"<{L1}i", *ints(L1, -1000, 1000)))
        out.append(struct.pack(f"<{W * L1}b", *ints(W * L1, -8, 8)))
        out.append(struct.pack(f"<{L2}i", *ints(L2, -1500, 1500)))
        l2 = []
        for _ in range(L2IN // 4):          # file layout [L2IN/4][L2][4]; inputs 30 and 31 are padding (zero)
            for _ in range(L2):
                l2 += ints(4, -25, 25)
        for c in range(L2IN // 4 - 1, L2IN // 4):
            for o in range(L2):
                for k in range(4):
                    if 4 * c + k >= 2 * (L1 - 1):
                        l2[(c * L2 + o) * 4 + k] = 0
        out.append(struct.pack(f"<{L2 * L2IN}b", *l2))
        out.append(struct.pack("<i", *ints(1, -100, 100)))
        out.append(struct.pack(f"<{L2}b", *ints(L2, -10, 10)))
    return b"".join(out)


def threat_trailer():
    """"CHAOTTH1", <4I dims Wt 0 0, then int8 rows dims x Wt: a block of THR_BLOCK pseudo-random values in [-8, 8]
    repeated (THR_BLOCK is prime, so each row starts at another place of the block)."""
    g = lcg(20261130)
    block = bytes((next(g) % 17 - 8) & 0xFF for _ in range(THR_BLOCK))
    n = THR_DIMS * THR_WT
    rows = (block * (n // THR_BLOCK + 1))[:n]
    return b"CHAOTTH1" + struct.pack("<4I", THR_DIMS, THR_WT, 0, 0) + rows


def main():
    args = sys.argv[1:]
    threats = "--threats" in args
    args = [a for a in args if a != "--threats"]
    if len(args) != 1:
        sys.exit(__doc__)
    data = build(threats)
    expected = TESTNET_SHA256
    if threats:
        data += threat_trailer()
        expected = TESTNET_THREATS_SHA256
    h = hashlib.sha256(data).hexdigest()
    if h != expected:
        sys.exit(f"testnet: sha256 {h}, expected {expected}")
    open(args[0], "wb").write(data)
    print(h)


if __name__ == "__main__":
    main()
