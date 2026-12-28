"""The file of training records written by the engine's self-play (src/selfplay.cpp): the one definition of the format on
the Python side. Standard library only; raw() needs numpy.

A file is a header of 118 bytes ("STONEREC", format version, record size, variant, zeros) and then records of 118 bytes.
A file of another variant, another version, or without a header is refused.

  record    board u8[90]      piece codes a0..i9: kind (1..8 = K R N B A C P face-down) | colour << 4 (0 red, 1 black)
            stm u8            side to move, 0 red
            pool i8[2][7]     [colour][R N B A C P K] pieces that can still be face down, as the side to move knows them
            score i16         search score, for the side to move
            result i8         result of the game for the side to move: 1, 0, -1
            flags u8          1 in check, 2 the move captures, 4 the move reveals, bits 3-7 search depth (at most 31)
            ply, move u16     plies played; the move chosen, from | to << 7 (0: not recorded)
            quiet u8          plies since the last capture or reveal
            own_quiet u8[2]   moves in a row of red and black without a capture or a reveal (the 10-move limit)
            king_home i8[2]   the square where the king of red and black was turned over, -1 while it is face down
"""
import os
import struct

MAGIC, VERSION, SIZE, STONEFISH = b"STONEREC", 2, 118, 2
HEADER = struct.pack("<8sHHB", MAGIC, VERSION, SIZE, STONEFISH).ljust(SIZE, b"\0")
FIELDS = [("board", "u1", (90,)), ("stm", "u1"), ("pool", "i1", (2, 7)), ("score", "<i2"), ("result", "i1"), ("flags", "u1"),
          ("ply", "<u2"), ("move", "<u2"), ("quiet", "u1"), ("own_quiet", "u1", (2,)), ("king_home", "i1", (2,))]  # np.dtype
_RECORD = struct.Struct("<90sB14bhbBHHB2B2b")
assert _RECORD.size == SIZE
FLAGS = 108          # the byte of the flags
KINDS = ".KRNBACPX"  # by the kind of a piece code; X face down
SLOTS = "RNBACPK"    # the slots of the pool


def count(path):
    """The number of records of a file; ValueError when it is not a file of chaotic jieqi records."""
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        head = f.read(SIZE)
    if head[:8] != MAGIC:
        raise ValueError(f"{path}: not a file of training records (no header)")
    if head != HEADER:
        raise ValueError(f"{path}: training records of another variant or format version")
    if size % SIZE:
        raise ValueError(f"{path}: {size} bytes, not a whole number of {SIZE}-byte records")
    return size // SIZE - 1


def raw(path, first=0, n=None):
    """Records first .. first + n of a file as a read-only (N, 118) uint8 array on the disk."""
    import numpy as np
    total = count(path)
    n = total - first if n is None else n
    if first < 0 or n < 0 or first + n > total:
        raise ValueError(f"{path}: records {first}..{first + n} of {total}")
    if n == 0:
        return np.empty((0, SIZE), np.uint8)
    return np.memmap(path, np.uint8, "r", offset=(first + 1) * SIZE, shape=(n, SIZE))


def unpack(b):
    """One record of bytes -> dict (pool: [red, black], 7 counts each)."""
    v = _RECORD.unpack(b)
    return dict(board=v[0], stm=v[1], pool=[v[2:9], v[9:16]], score=v[16], result=v[17], flags=v[18], ply=v[19], move=v[20],
                quiet=v[21], own_quiet=v[22:24], king_home=v[24:26])


def pack(r):
    return _RECORD.pack(bytes(r["board"]), r["stm"], *r["pool"][0], *r["pool"][1], r["score"], r["result"], r["flags"], r["ply"],
                        r["move"], r["quiet"], *r["own_quiet"], *r["king_home"])


def to_fen(r):
    """The position of a record (a dict of unpack(), or a numpy record), as its side to move sees it."""
    rows = []
    for rank in range(9, -1, -1):
        out, empty = "", 0
        for p in map(int, r["board"][rank * 9:rank * 9 + 9]):
            if not p:
                empty += 1
                continue
            out += (str(empty) if empty else "") + (KINDS[p & 15].lower() if p >> 4 else KINDS[p & 15])
            empty = 0
        rows.append(out + (str(empty) if empty else ""))
    pool = ""
    for c in range(2):
        for kind in "RACPNBK":
            n = int(r["pool"][c][SLOTS.index(kind)])
            if n:
                pool += (kind.lower() if c else kind) + str(n)
    homes = " ".join("-" if h < 0 else "abcdefghi"[h % 9] + str(h // 9) for h in map(int, r["king_home"]))
    return (f"{'/'.join(rows)} {'b' if r['stm'] else 'w'} {pool or '-'} {int(r['quiet'])} {int(r['ply']) // 2 + 1} "
            f"{int(r['own_quiet'][0])} {int(r['own_quiet'][1])} {homes}")


def from_fen(fen, score, result, flags, ply, move=0):
    """The bytes of the record of a FEN (as the side to move sees it)."""
    rows, stm, pool, quiet, _, red, black, *homes = fen.split()
    board = []
    for row in reversed(rows.split("/")):
        for ch in row:
            board += [0] * int(ch) if ch.isdigit() else [KINDS.index(ch.upper()) | (16 if ch.islower() else 0)]
    counts = [[0] * 7, [0] * 7]
    if pool != "-":
        for ch, n in zip(pool[::2], pool[1::2]):
            counts[ch.islower()][SLOTS.index(ch.upper())] = int(n)
    return pack(dict(board=board, stm=int(stm == "b"), pool=counts, score=max(-32000, min(32000, score)), result=result, flags=flags,
                     ply=ply, move=move, quiet=int(quiet), own_quiet=(int(red), int(black)), king_home=[-1 if h == "-" else int(h[1]) * 9 + "abcdefghi".index(h[0]) for h in homes]))
