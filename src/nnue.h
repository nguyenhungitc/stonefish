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

// The network evaluation: the HNN evaluator of src/hnn/ (hnnue.h: inputs, head and file format), trained by
// train/train.py. EvalFile takes a raw STONENN1 net (.hnn) or a STONENL1 / STONENZ1 compressed one (.nnue),
// recognised by its magic. Without a net the search uses the classical evaluation (eval.h).
#pragma once
#include "hnn/hnnue.h"
#include "position.h"

#include <string>

namespace stonefish::nnue {

struct Accumulator {
    hnn::Acc hnn;  // int16 accumulators, PSQT, material and quiet count
};

// Feature changes caused by one move (computed from the position before the move). A default Dirty is a null
// move.
struct Dirty {
    hnn::Delta hd;
};

bool load(const std::string& path, std::string* error = nullptr);
bool load_buffer(const uint8_t* data, std::size_t size, std::string* error = nullptr);  // a net file's bytes
void unload();
void set_flush_denormals();  // call once per thread that evaluates
bool loaded();
std::string net_desc();  // one line about the loaded net, for the UCI info string

// evaluate() carries the 80-ply damping and a material scale already (hnn::runtime_value), so Rule40Div applies
// to the classical evaluation only. The damping goes by the quiet count, which the transposition table's
// key does not hold: the search therefore keeps evaluate_base(), the value before the damping, and gets the
// value at the node's own count with value_at().
void refresh(const Position& pos, Accumulator& acc);
void make_dirty(const Position& pos, Move m, Dirty& d);  // m carries the reveal for a dark mover
void update(const Accumulator& prev, Accumulator& next, const Dirty& d);
Value evaluate(const Accumulator& acc, Color stm);
int evaluate_base(const Accumulator& acc, Color stm);
Value value_at(int base, int quiet);
Value evaluate(const Position& pos);  // full refresh; for tools and the root

}  // namespace stonefish::nnue
