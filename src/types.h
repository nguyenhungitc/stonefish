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

// Core types of the engine.
#pragma once
#include <cstdint>
#include <cstddef>

namespace stonefish {

enum Color : int { RED = 0, BLACK = 1 };
constexpr Color operator~(Color c) { return Color(c ^ 1); }

// DARK is a face-down piece; its movement role is fixed by the square it stands on
// (dark pieces never leave their starting point without being revealed). The one on e0 or e9 moves like a king at
// home; the kings themselves may be under any face-down piece.
enum PieceType : int {
    NO_TYPE = 0, KING = 1, ROOK = 2, HORSE = 3, ELEPHANT = 4, ADVISOR = 5, CANNON = 6, SOLDIER = 7, DARK = 8
};
// Hidden identities ("urn slots") are the seven kinds: slot = type - ROOK, the king last.
constexpr int NUM_SLOTS = 7, KING_SLOT = 6;
constexpr int URN_INIT[NUM_SLOTS] = {2, 2, 2, 2, 2, 5, 1};  // R N B A C P K, of each colour
constexpr PieceType slot_type(int slot) { return slot == KING_SLOT ? KING : PieceType(slot + ROOK); }
constexpr int type_slot(PieceType t) { return t == KING ? KING_SLOT : int(t) - ROOK; }

using Piece = uint8_t;  // 0 = empty, otherwise type | color << 4
constexpr Piece NO_PIECE = 0;
constexpr Piece make_piece(Color c, PieceType t) { return Piece(int(t) | (int(c) << 4)); }
constexpr PieceType type_of(Piece p) { return PieceType(p & 15); }
constexpr Color color_of(Piece p) { return Color(p >> 4); }
constexpr int PIECE_CODES = 32;
// What a face-down piece can turn out to be: a kind of either colour, whoever moves it. An outcome is a number
// below NUM_OUTCOMES, the kinds of `us` first, so that the search sees the same order for both sides.
constexpr int NUM_OUTCOMES = 2 * NUM_SLOTS;
constexpr Piece outcome_piece(Color us, int o) { return make_piece(o < NUM_SLOTS ? us : ~us, slot_type(o % NUM_SLOTS)); }

constexpr int NUM_SQ = 90;
constexpr int file_of(int s) { return s % 9; }
constexpr int rank_of(int s) { return s / 9; }
constexpr int make_sq(int f, int r) { return r * 9 + f; }
// Red's home rank is 0; Red soldiers move towards rank 9.
constexpr bool own_half(Color c, int s) { return c == RED ? rank_of(s) <= 4 : rank_of(s) >= 5; }
constexpr bool in_palace(Color c, int s) {  // the home palace: of the face-down pieces, not of a revealed king
    return file_of(s) >= 3 && file_of(s) <= 5 && (c == RED ? rank_of(s) <= 2 : rank_of(s) >= 7);
}
// The palace of a king revealed on `home`: the 3 x 3 squares around it, shifted onto the board. Its lowest square:
constexpr int palace_corner(int home) {
    const int f = file_of(home) - 1, r = rank_of(home) - 1;
    return make_sq(f < 0 ? 0 : f > 6 ? 6 : f, r < 0 ? 0 : r > 7 ? 7 : r);
}
constexpr bool in_king_palace(int home, int s) {
    const int df = file_of(s) - file_of(palace_corner(home)), dr = rank_of(s) - rank_of(palace_corner(home));
    return df >= 0 && df <= 2 && dr >= 0 && dr <= 2;
}

// Move: from (7 bits) | to (7 bits) | revealed piece (5 bits, a Piece; only for face-down movers inside the search).
using Move = uint32_t;
constexpr Move MOVE_NONE = 0;
constexpr Move MOVE_NULL = 0x3FFFu;  // from = to = 127
constexpr Move make_move(int from, int to, Piece reveal = NO_PIECE) { return Move(from | (to << 7) | (int(reveal) << 14)); }
constexpr int from_sq(Move m) { return int(m & 127); }
constexpr int to_sq(Move m) { return int((m >> 7) & 127); }
constexpr Piece reveal_of(Move m) { return Piece((m >> 14) & 31); }
constexpr Move base_move(Move m) { return m & 0x3FFFu; }

using Value = int;
constexpr Value VALUE_ZERO = 0;
constexpr Value VALUE_DRAW = 0;
constexpr int MAX_PLY = 120;
constexpr Value VALUE_MATE = 32000;
constexpr Value VALUE_INFINITE = 32001;
constexpr Value VALUE_NONE = 32002;
constexpr Value VALUE_MATE_IN_MAX_PLY = VALUE_MATE - MAX_PLY;
constexpr Value VALUE_MATED_IN_MAX_PLY = -VALUE_MATE_IN_MAX_PLY;
constexpr Value VALUE_KNOWN_WIN = 20000;   // a win by repetition; a score from here on is a known win
constexpr Value mate_in(int ply) { return VALUE_MATE - ply; }
constexpr Value mated_in(int ply) { return -VALUE_MATE + ply; }

enum Bound : uint8_t { BOUND_NONE = 0, BOUND_UPPER = 1, BOUND_LOWER = 2, BOUND_EXACT = 3 };

}  // namespace stonefish
