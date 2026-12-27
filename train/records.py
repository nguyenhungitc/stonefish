#!/usr/bin/env python3
"""TrainRecords, the records of the engine's self-play (the format: recfile.py), as the trainers read them.

  keep_mask      the training filter (no position in check, no capture unless asked, no position where the 10-move limit
                 may bind, no mate score, no damaged record)
  load_records   filtered records of files, in one array
  fields         a batch of raw records (torch tensor) -> board, stm, pool, score, result, flags
  fit_k          the score scale K of P(win) ~ sigmoid(score / K)
"""
import sys
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import recfile  # noqa: E402

REC, SIZE = np.dtype(recfile.FIELDS), recfile.SIZE
assert REC.itemsize == SIZE
# columns of a raw (N, SIZE) uint8 array
STM, POOL, SCORE, RESULT, FLAGS, PLY, QUIET, OWN, KING_HOME = (REC.fields[k][1] for k in ("stm", "pool", "score", "result", "flags", "ply", "quiet", "own_quiet", "king_home"))
POOL_INIT = [2, 2, 2, 2, 2, 5, 1]


def keep_mask(a, keep_captures=False, min_ply=0):
    """Training filter on (N,SIZE) records: no in-check (flag 1), no captures (flag 2) unless asked, ply >= min_ply, no
    mate / known-win scores (a side that can take the king has one), and not at the 10-move limit, where the side to
    move may only reveal or capture: the network does not see the counters."""
    flags = a[:, FLAGS]
    ply = a[:, PLY].astype(np.int64) | (a[:, PLY + 1].astype(np.int64) << 8)
    keep = (flags & 1) == 0
    if not keep_captures:
        keep &= (flags & 2) == 0
    keep &= ply >= min_ply
    score = a[:, SCORE:SCORE + 2].copy().view("<i2")[:, 0]
    keep &= np.abs(score) < 20000
    keep &= np.where(a[:, STM] == 0, a[:, OWN], a[:, OWN + 1]) < 10
    # Malformed records (seen once: a page-cache page corrupted in RAM) would index outside the feature table.
    board = a[:, :90]
    pool = a[:, POOL:POOL + 14].view(np.int8)
    keep &= ~(((board & 15) > 8) | ((board >> 4) > 1)).any(1) & (a[:, STM] <= 1)
    keep &= ~((pool < 0) | (pool > np.array(POOL_INIT * 2, dtype=np.int8))).any(1)
    home = a[:, KING_HOME:KING_HOME + 2].view(np.int8)
    keep &= ((home >= -1) & (home < 90)).all(1)
    return keep


def load_records(paths, max_records=0, keep_captures=False, min_ply=0):
    """Loads and filters record files into one preallocated array (peak memory ~ kept size), in order.
    Returns (records, total records read)."""
    chunk = 4_000_000
    counts, total = [], 0
    for p in paths:  # pass 1: kept counts per file
        m = recfile.raw(p)
        total += len(m)
        counts.append(sum(int(keep_mask(np.asarray(m[i:i + chunk]), keep_captures, min_ply).sum())
                          for i in range(0, len(m), chunk)))
    out = np.empty((sum(counts), SIZE), dtype=np.uint8)
    pos = 0
    for p in paths:  # pass 2: fill
        m = recfile.raw(p)
        for i in range(0, len(m), chunk):
            a = np.asarray(m[i:i + chunk])
            k = a[keep_mask(a, keep_captures, min_ply)]
            out[pos:pos + len(k)] = k
            pos += len(k)
    assert pos == len(out)
    if max_records and len(out) > max_records:
        out = out[-max_records:]
    return out, total


def fields(raw):
    """raw: (B,SIZE) uint8 tensor on device -> board, stm, pool (B,2,7), score, result, flags."""
    board = raw[:, :90].long()
    stm = raw[:, STM].long()
    pool = raw[:, POOL:POOL + 14].to(torch.int8).long().view(-1, 2, 7)
    score = (raw[:, SCORE].long() | (raw[:, SCORE + 1].long() << 8))
    score = torch.where(score >= 32768, score - 65536, score)
    result = raw[:, RESULT].to(torch.int8).long()
    flags = raw[:, FLAGS].long()
    return board, stm, pool, score, result, flags


def fit_k(score, result):
    """Fit P(win) ~ sigmoid(score/K) on decisive-or-draw outcomes (score in cp, |score| < 3000)."""
    m = score.abs() < 3000
    s = score[m].double()
    y = (result[m].double() + 1) / 2
    best = None
    for K in range(100, 1500, 10):
        p = torch.sigmoid(s / K).clamp(1e-6, 1 - 1e-6)
        ll = -(y * p.log() + (1 - y) * (1 - p).log()).mean().item()
        if best is None or ll < best[1]:
            best = (K, ll)
    return best[0]

