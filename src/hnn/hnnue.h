/*
  Stonefish, a UCI chaotic jieqi engine
  Copyright (C) 2026 The Stonefish developers (see AUTHORS file)

  Stonefish is free software: you can redistribute it and/or modify
  it under the terms of the GNU General Public License as published by
  the Free Software Foundation, either version 3 of the License, or
  (at your option) any later version.

  Stonefish is distributed in the hope that it will be useful,
  but WITHOUT ANY WARRANTY; without even the implied warranty of
  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
  GNU General Public License for more details.

  You should have received a copy of the GNU General Public License
  along with this program.  If not, see <http://www.gnu.org/licenses/>.
*/

// The network evaluator, "HNN": a small net with cheap inputs (piece-square features, urn thresholds and palaces)
// and a head of layer stacks on the pairwise FT product. Trained by train/train.py.
//
// Inputs per perspective P: 16 piece kinds (own/opponent x K R N B A C P face-down) x 90 points, oriented so that P's
// home rank is rank 0 (orient in hnnue.cpp), plus 32 urn thresholds "urn[c][slot] >= j" (own colour first; urn_feat layout; a
// hidden king is the last threshold of its colour), plus, with input scheme 1 (header field), 2 x 56 palaces: where
// each revealed king's palace is (own first; palace_feat layout; none for a hidden king). The king's square does not
// tell the palace once the king has moved. Input scheme 0 has no palaces.
// At most 64 inputs are active: up to 32 pieces, and every revealed piece, king or not, has left the 32 thresholds.
// A move changes at most 2 + 1 + 1 + 1 inputs (from, captured, to, one urn threshold on a reveal, a revealed king's
// palace).
// FT: W int16 + 16 int32 PSQT; head: pairwise product of the halves -> W uint8, 16 layer stacks
// (bucket = min((pieces - 1) / 4, 7) + 8 if any face-down piece), W -> 16 -> [sqr, crelu] -> 32 -> 1 + skip,
// nn = (psqt + positional) / 16, then the post-processing with material = sum urn * value + face-up
// R N B A C on the board * value (no min with the revealed count) and the 80-ply damping.
// Threat features (optional, threats.h): one int8 row of Wt lanes per active attack of the position, added into the
// first Wt lanes of the accumulator (no PSQT). A move's attack changes are generated from the bitboards before it
// (make_delta) and applied with the move's piece-square changes (update); a refresh adds all active rows.
//
// File "STONENN1": 8-byte magic, <8I version(1) W nfeat inputScheme(0|1) npsqt(16) nstacks(16) l1(16) l2(32),
// then int16 ftB[W], int16 ftW[nfeat][W], int32 psqt[nfeat][16], then the 16 layer stacks (see load); then, for a
// net with threat features, the trailer "STONETH1", <4I dims (thr::DIMS) Wt 0 0, int8 rows[dims][Wt] (Wt a multiple
// of 32 up to W).
#pragma once
#include "position.h"
#include "threats.h"

#include <cstddef>
#include <cstdint>
#include <string>

namespace stonefish::hnn {

constexpr int MAX_W = 1024, NPSQT = 16;

struct Meta {
    int16_t material = 0, quiet = 0;
    int8_t pieces = 0, dark = 0;
};

struct alignas(64) Acc {
    int16_t v[2][MAX_W];  // threat rows included (lanes [0, Wt))
    int32_t ps[2][NPSQT];
    Meta m;
};

// Feature changes of one move (computed by make_delta from the position before the move).
struct Delta {
    bool valid = false;            // false: null move (copy, quiet + 1)
    int8_t nAdd = 0, nRem = 0;
    uint16_t add[2][2], rem[2][3];
    Meta m;
    // Threat features (a net that has them): the move's attack changes (raw tuples, threats.h), resolved to feature
    // indices per perspective by update().
    int16_t nThr = 0;
    uint32_t thr[thr::MAX_DIRTY];
};

bool threats_on();   // the loaded net has threat features
int threat_width();  // their row width Wt (0 without them)
// Full computation without the per-thread cache (tests).
void refresh_nocache(const Position& pos, Acc& acc);

bool is_hnn_file(const std::string& path);
bool load(const std::string& path, std::string* error);  // raw .hnn or a STONENL1/STONENZ1 compressed net
bool load_buffer(const uint8_t* data, std::size_t size, std::string* error);  // same, from memory
// Last successful load: container ("raw", "STONENL1", "STONENZ1"), file bytes, decoded bytes, decode time (ms).
struct LoadInfo { std::string fmt = "raw"; std::size_t fileBytes = 0, rawBytes = 0; double decodeMs = 0; std::string rawMd5; };  // rawMd5: of the decoded bytes
const LoadInfo& last_load();
void unload();
bool loaded();
int width();
int input_scheme();  // 1: with palaces
std::string head_desc();  // 'v1 L1 16 L2 32' or 'v3 L1 .. L2 .. [sq2]'
extern int g_scale;  // permille

void refresh(const Position& pos, Acc& acc);
void make_delta(const Position& pos, Move m, Delta& d);
void update(const Acc& prev, Acc& next, const Delta& d);
// The value in three steps:
//   base_value     the net's output scaled by material; it depends on the position only
//   damped_value   the base shrunk by the quiet count (the 80-ply damping), clamped
//   value_at       the damped value in the engine's units (HNNScale), clamped below a known win
// runtime_value = damped_value(base_value, the accumulator's count); evaluate = value_at of the same.
int base_value(const Acc& acc, Color stm, int* psqtRaw = nullptr, int* positionalRaw = nullptr);
int damped_value(int base, int quiet);
int runtime_value(const Acc& acc, Color stm, int* psqtRaw = nullptr, int* positionalRaw = nullptr);
Value value_at(int base, int quiet);
Value evaluate(const Acc& acc, Color stm);
// The base value as the search keeps it in the transposition table (16 bits), whose key does not hold the
// quiet count: value_at(evaluate_base(acc, stm), count) is the value at any count. Clamped to BASE_MAX, so
// it differs from evaluate() only beyond that, where the damped value is at least 17,818 at every count.
constexpr int BASE_MAX = 32000;
int evaluate_base(const Acc& acc, Color stm);

}  // namespace stonefish::hnn
