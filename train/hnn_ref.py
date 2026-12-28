"""Exact numpy re-implementation of the engine's integer inference for HNN small nets (src/hnn/hnnue.cpp, STONENN1 files):
piece-square, urn threshold and palace inputs, the pairwise FT product and the 16 layer stacks (hnnue.h).
Bit-identical to the engine, for version-1 nets (the standard head L1 16, L2 32), with or without the threat features
of a STONETH1 trailer (threats.py). train.py takes such a net as its teacher (--teacher).

  net = Net(path); d = features(records, net.scheme); acc, ps = accumulate(net, d['feats'], d['board'])
  x = ft_out(acc, d['stm']); pos, _ = heads(net, x, d['bucket'])
  value = runtime(d, psqt_term(ps, d['stm'], d['bucket']) + pos)
  psqt, positional, value = evaluate(net, records)   # the same in one call
"""
import struct

import numpy as np
import torch

import records as T
import threats as TH

MAGIC = b"STONENN1"
NPSQT = 16
PIECE_FEATS = 16 * 90
URN_SIDE = 16
URN_FEATS = 2 * URN_SIDE
URN_OFF = np.array([0, 2, 4, 6, 8, 10, 15])
URN_INIT = np.array([2, 2, 2, 2, 2, 5, 1])
PIECE_VAL = np.array([943, 438, 168, 190, 491, 101, 0])  # R N B A C P K, as hnnue.cpp
PALACE_SIDE = 56  # palace corners: ranks 0..7 x files 0..6
NCOL = 36 + URN_FEATS + 2  # feature slots per perspective (pieces, urn thresholds, palaces; -1 padded)


def nfeat(scheme):
    """Input scheme 0: pieces and urn thresholds; 1: the palaces of the revealed kings too."""
    assert scheme in (0, 1), "unknown input scheme"
    return PIECE_FEATS + URN_FEATS + (2 * PALACE_SIDE if scheme else 0)


def orient(p, s):
    """p: perspective colour (array or int), s: square -> the inputs' orientation (own home rank = 0)."""
    return np.where(p == 0, s, (9 - s // 9) * 9 + s % 9)


def palace_index(p, home):
    """The palace (0..55) of a king revealed on square home, as perspective p sees it."""
    o = orient(p, home)
    return np.clip(o // 9 - 1, 0, 7) * 7 + np.clip(o % 9 - 1, 0, 6)


class Net:
    def __init__(self, path):
        b = open(path, "rb").read()
        assert b[:8] == MAGIC, "not a STONENN1 file"
        version, w, nf, scheme, npsqt, nst, l1, l2 = struct.unpack_from("<8I", b, 8)
        assert version == 1 and npsqt == 16 and nst == 16 and l1 == 16 and l2 == 32 and nf == nfeat(scheme), "bad header"
        self.W, self.scheme, self.nfeat = w, scheme, nf
        o = 40
        self.ftB = np.frombuffer(b, "<i2", w, o).astype(np.int32); o += 2 * w
        self.ftW = np.frombuffer(b, "<i2", nf * w, o).reshape(nf, w); o += 2 * nf * w
        self.psqt = np.frombuffer(b, "<i4", nf * 16, o).reshape(nf, 16); o += 4 * nf * 16
        l1b, l1w, l2b, l2w, fb, fw = [], [], [], [], [], []
        for s in range(16):
            l1b.append(np.frombuffer(b, "<i4", 16, o)); o += 64
            l1w.append(np.frombuffer(b, np.int8, w * 16, o).reshape(w // 4, 16, 4).transpose(1, 0, 2).reshape(16, w)); o += w * 16
            l2b.append(np.frombuffer(b, "<i4", 32, o)); o += 128
            l2w.append(np.frombuffer(b, np.int8, 1024, o).reshape(8, 32, 4).transpose(1, 0, 2).reshape(32, 32)); o += 1024
            fb.append(np.frombuffer(b, "<i4", 1, o)[0]); o += 4
            fw.append(np.frombuffer(b, np.int8, 32, o)); o += 32
        self.thrWt, self.thrW = 0, None
        if o < len(b):  # the threat trailer: magic, <4I dims Wt 0 0, int8 rows dims x Wt
            assert b[o:o + 8] == TH.MAGIC, "HNN file size"
            dims, wt, z0, z1 = struct.unpack_from("<4I", b, o + 8)
            assert dims == TH.DIMS and wt and wt % 32 == 0 and wt <= w and not z0 and not z1, "bad threat trailer header"
            o += 24
            self.thrWt = wt
            self.thrW = np.frombuffer(b, np.int8, dims * wt, o).reshape(dims, wt); o += dims * wt
            self.thrW_t = torch.from_numpy(self.thrW.astype(np.float32))
        assert o == len(b), "HNN file size"
        self.l1b, self.l1w, self.l2b, self.l2w = np.stack(l1b), np.stack(l1w), np.stack(l2b), np.stack(l2w)
        self.fb, self.fw = np.array(fb), np.stack(fw)
        self.ftW_t = torch.from_numpy(self.ftW.astype(np.float32))
        self.psqt_t = torch.from_numpy(self.psqt.astype(np.float64))


def features(a, scheme):
    """a: (N,118) records -> dict; feats (N,2,70) indexed by absolute colour (0 red, 1 black), -1 padded."""
    N = len(a)
    board = a[:, :90].astype(np.int64)
    typ, col = board & 15, board >> 4
    stm = a[:, T.STM].astype(np.int64)
    urn = a[:, T.POOL:T.POOL + 14].view(np.int8).reshape(N, 2, 7).astype(np.int64)
    quiet = a[:, T.QUIET].astype(np.int64)
    occ = typ > 0
    darkTotal = ((typ == 8) & occ).sum(1)
    pieces = occ.sum(1)
    up = np.zeros((N, 2, 6), np.int64)
    for c in range(2):
        for sl in range(6):
            up[:, c, sl] = ((typ == sl + 2) & (col == c)).sum(1)
    home = a[:, T.KING_HOME:T.KING_HOME + 2].view(np.int8).astype(np.int64)
    order = np.argsort(~occ, axis=1, kind="stable")[:, :36]
    t_o, c_o = np.take_along_axis(typ, order, 1), np.take_along_axis(col, order, 1)
    feats = np.full((N, 2, NCOL), -1, np.int64)
    for p in range(2):
        o = orient(p, order)
        f = (np.where(c_o == p, 0, 8) + t_o - 1) * 90 + o
        feats[:, p, :36] = np.where(t_o > 0, f, -1)
        k = 36
        for c in range(2):
            for sl in range(7):
                for j in range(1, URN_INIT[sl] + 1):
                    feats[:, p, k] = np.where(urn[:, c, sl] >= j, PIECE_FEATS + (0 if c == p else URN_SIDE) + URN_OFF[sl] + j - 1, -1)
                    k += 1
            if scheme:
                feats[:, p, 36 + URN_FEATS + c] = np.where(
                    home[:, c] >= 0, PIECE_FEATS + URN_FEATS + (0 if c == p else PALACE_SIDE) + palace_index(p, home[:, c]), -1)
    bucket = np.minimum((pieces - 1) // 4, 7) + np.where(darkTotal > 0, 8, 0)
    mat = (urn * PIECE_VAL).sum((1, 2)) + (up[:, :, :5] * PIECE_VAL[:5]).sum((1, 2))
    return dict(feats=feats, board=board, stm=stm, urn=urn, up=up, quiet=quiet, bucket=bucket, pieces=pieces, darkTotal=darkTotal,
                material=mat, result=a[:, T.RESULT].view(np.int8).astype(np.int64),
                score=a[:, T.SCORE:T.SCORE + 2].copy().view("<i2")[:, 0].astype(np.int64))


_TF = None  # the threat featurizer on the CPU (threats.py), made once


def threat_sums(net, board):
    """(N,2,Wt) int64: the sum of the active threat rows of each absolute perspective (threats.py)."""
    global _TF
    N = len(board)
    if _TF is None:
        _TF = TH.ThreatFeaturizer(torch.device("cpu"))
    flat, offsets = _TF.bags(torch.from_numpy(np.asarray(board, np.uint8)), torch.from_numpy(np.tile(np.arange(2), (N, 1))))
    t = torch.nn.functional.embedding_bag(flat, net.thrW_t, offsets, mode="sum")
    return t.numpy().astype(np.int64).reshape(N, 2, net.thrWt)


def accumulate(net, feats, board=None):
    """feats (N,2,K) -> acc (N,2,W) int64 (wrapped to int16), psqt (N,2,16) int64 (wrapped to int32). A net with
    threat features also needs the boards (N,90)."""
    N, _, K = feats.shape
    f = torch.from_numpy(feats.reshape(N * 2, K))
    valid = f >= 0
    idx = torch.where(valid, f, torch.zeros_like(f))
    acc = torch.nn.functional.embedding_bag(idx, net.ftW_t, per_sample_weights=valid.float(), mode="sum")
    acc = acc.numpy().astype(np.int64) + net.ftB
    if net.thrWt:
        assert board is not None, "a net with threat features: pass board"
        acc = acc.reshape(N, 2, net.W)
        acc[:, :, :net.thrWt] += threat_sums(net, board)
    acc = ((acc + 32768) % 65536 - 32768).reshape(N, 2, net.W)
    ps = torch.nn.functional.embedding_bag(idx, net.psqt_t, per_sample_weights=valid.double(), mode="sum")
    ps = ps.numpy().astype(np.int64).reshape(N, 2, NPSQT)
    return acc, (ps + 2**31) % 2**32 - 2**31


def tdiv(a, b):  # C integer division (truncate toward zero)
    q = np.abs(a) // abs(b)
    return np.where((a < 0) ^ (b < 0), -q, q)


def ft_out(acc, stm):
    """pairwise product of each half, [side to move, opponent] -> (N, W) values 0..127."""
    ar = np.arange(len(stm))
    us, them = acc[ar, stm], acc[ar, 1 - stm]
    H = acc.shape[2] // 2

    def pw(v):
        a = np.clip(v[:, :H], 0, 127); b = np.clip(v[:, H:], 0, 127)
        return (a * b) >> 7
    return np.concatenate([pw(us), pw(them)], 1)


def heads(net, x, bucket):
    """exact integer layer stacks; returns positional (N,), first (N,16)."""
    first = np.zeros((len(x), net.l1w.shape[1]), np.int64)
    xf = x.astype(np.float64)
    for b in np.unique(bucket):
        m = bucket == b
        first[m] = np.rint(xf[m] @ net.l1w[b].astype(np.float64).T).astype(np.int64) + net.l1b[b]
    c = np.clip(first[:, :15], -32768, 32767)
    sq = np.minimum(127, (c * c) >> 19)
    cr = np.clip(first[:, :15] >> 6, 0, 127)
    sin = np.concatenate([sq, cr, np.zeros((len(first), 2), np.int64)], 1)
    second = np.einsum('ni,noi->no', sin, net.l2w[bucket].astype(np.int64)) + net.l2b[bucket]
    out = net.fb[bucket] + (net.fw[bucket].astype(np.int64) * np.clip(second >> 6, 0, 127)).sum(1)
    return out + tdiv(first[:, 15] * 9600, 8128), first


def psqt_term(ps, stm, bucket):
    ar = np.arange(len(stm))
    return tdiv(ps[ar, stm, bucket] - ps[ar, 1 - stm, bucket], 2)


def runtime(d, nnsum):
    nn = tdiv(nnsum, 16)
    ms = 935 + d["material"] * 93 // 5116
    v = tdiv(nn * ms, 1024)
    v = tdiv(v * (218 - np.minimum(d["quiet"], 120)), 176)
    return np.clip(v, -29507, 29507)


def evaluate(net, records):
    """-> (psqt, positional, runtime) int arrays."""
    d = features(records, net.scheme)
    acc, ps = accumulate(net, d["feats"], d["board"])
    x = ft_out(acc, d["stm"])
    pos, _ = heads(net, x, d["bucket"])
    psq = psqt_term(ps, d["stm"], d["bucket"])
    return psq, pos, runtime(d, psq + pos)

