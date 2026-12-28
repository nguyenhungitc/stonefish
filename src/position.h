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

// Board state, move generation and make/unmake for chaotic jieqi (docs/rules.md).
//
// Information model (from the point of view of the player the engine plays for):
//   urn[c][slot]  pieces of colour c still unaccounted for among the face-down pieces of both sides: one pool.
//   Captured face-down pieces whose identity the observer did not see stay in the urn, so it can hold more pieces than
//   there are face-down ones. A king never does: capturing it ends the game, so everyone knows that a hidden king
//   (urn[c][KING_SLOT] = 1) is under one of the D face-down pieces on the board, each with probability 1 / D.
//   A face-down piece, whoever moves it, is therefore the king of c with probability 1 / D, and the piece (c, t) with
//   probability (D - K) / D * urn[c][t] / (urnTotal - K), where K is the number of hidden kings (draw_weight).
//   From then on it belongs to c.
// Inside the search, capturing a face-down piece branches on "the enemy king", "the own king" and "the game goes on":
// in the last case the piece was no king, and by exchangeability the urn is left unchanged. Moving one is a chance node.
//
// Four notions of a move or a check are kept apart (docs/engine.md, section 2):
//   gen_moves()   the moves that follow the movement of the pieces. Leaving the king open is allowed.
//   gen_legal()   those the rules accept: gen_moves() under the 10-move limit.
//   safe(m)       the king of the mover cannot be taken after m (before the reveal).
//   checkHist     the side to move is in check now; threatHist: and its king could not be taken before the last
//                 move, which is what perpetual check is judged by.
#pragma once
#include "tables.h"
#include "bitboard.h"
#include "types.h"

#include <bitset>
#include <string>
#include <vector>

namespace stonefish {

struct StateInfo {
    uint64_t key;        // key before the move
    Piece captured;
    int16_t quiet;       // the counters before the move
    int8_t ownQuiet[2];
    bool revealed;       // the mover was face down
    bool kingOpen;       // kingOpen before the move
    int8_t kingSq[2], kingHome[2];  // before the move
    int16_t lastIrrev;   // irreversible boundary before the move
    int16_t urnMean;     // urnMean before the move (a reveal changes it)
};

constexpr int QUIET_LIMIT = 80;      // quiet moves (no reveal, no capture) of both sides together that draw
constexpr int OWN_QUIET_LIMIT = 10;  // quiet moves in a row of a side with face-down pieces: then it must progress
// 1: a repetition without checks is adjudicated by the perpetual-chase rule (docs/rules.md, section 7); 0: chases
// are not looked at (the other rules of repetition stay).
extern int g_chaseRule;
constexpr int MAX_MOVES = 256;  // a bound: 119 moves of a full set of face-up pieces, 109 of 16 face-down ones

class Position {
public:
    // The sets of pieces, kept beside board[] by set_fen and do / undo_move: occBB all pieces; byColorBB[c];
    // byRoleBB[t] the pieces that move as t (a face-down piece under the role of its start point, T.darkRole);
    // darkBB the face-down pieces of both colours.
    Bitboard occBB = 0;
    Bitboard byColorBB[2] = {0, 0};
    Bitboard byRoleBB[9] = {};
    Bitboard darkBB = 0;
    Piece board[NUM_SQ];
    Color stm = RED;
    int8_t urn[2][NUM_SLOTS];
    int8_t urnTotal;     // of both colours; at least the number of face-down pieces on the board
    // The mean value (PieceValue) of a piece of the urn that is no king, as Red sees it: red pieces count for, black
    // ones against; 0 when there is none. urn_mean_value gives it for either side. Kept by set_fen, do / undo_move, apply_observed.
    int16_t urnMean = 0;
    int8_t darkCount[2];
    int8_t kingSq[2];    // -1 while the king is face down, and after it was taken (see king_gone)
    int8_t kingHome[2];  // where the king was revealed, which fixes its palace; -1 while it is face down
    int16_t quiet = 0;             // moves of both sides since the last reveal or capture
    int8_t ownQuiet[2] = {0, 0};   // moves of a side in a row without a reveal or a capture, at most OWN_QUIET_LIMIT;
                                   // 0 for a side without face-down pieces
    uint8_t plist[2][32];          // a side can own up to 32 pieces: its own 16 and 16 face-down ones
    int8_t pcount[2];
    int8_t pidx[NUM_SQ];
    uint64_t key = 0;    // board, side to move, urn and palaces (which change only with the urn): what a repetition compares
    // The side to move can take the enemy king: the last mover left it open. While it is false, do_move finds the
    // new check flag from the move alone.
    bool kingOpen = false;
    // Game + search history, one entry per position: the key, "the side to move is in check", and "the last move
    // made a new threat to its king" (in check, and the king could not be taken before that move either).
    std::vector<uint64_t> keyHist;
    std::vector<uint8_t> checkHist, threatHist;
    std::vector<Move> moveHist;  // moveHist[j]: base move played from position j (MOVE_NULL for a null move)
    int lastIrrev = 0;  // index into keyHist of the latest position after an irreversible move

    int firstPly = 0;   // plies before keyHist[0], from the move number of the fen

    Position() { keyHist.reserve(1024); checkHist.reserve(1024); threatHist.reserve(1024); moveHist.reserve(1024); }

    // FEN: board (ranks 9..0, X/x = face down), side, pool, quiet moves, move number, own quiet moves of Red, of Black,
    // the squares where the kings of Red and Black were revealed (- while face down).
    bool set_fen(const std::string& fen, std::string* error = nullptr);
    // Move of a game record: from-to, then letters read by position, never by case: the piece a face-down mover
    // turned out to be, then the face-down piece it took, when that was seen.
    bool apply_token(const std::string& token, std::string* error = nullptr);
    // Same as apply_token with parsed parts (NO_PIECE when there is none or it was not seen).
    bool apply_observed(Move base, Piece reveal, Piece captured, std::string* error = nullptr);
    std::string fen() const;
    std::string pretty() const;

    PieceType role(int s) const {
        const Piece p = board[s];
        return type_of(p) == DARK ? PieceType(T.darkRole[color_of(p)][s]) : type_of(p);
    }
    bool is_dark_move(Move m) const { return type_of(board[from_sq(m)]) == DARK; }
    bool is_capture(Move m) const { return board[to_sq(m)] != NO_PIECE; }
    bool progresses(Move m) const { return is_dark_move(m) || is_capture(m); }  // restarts the counters
    bool takes_king(Move m) const { return type_of(board[to_sq(m)]) == KING; }  // the revealed one
    bool takes_dark(Move m) const { return type_of(board[to_sq(m)]) == DARK; }
    int dark_total() const { return darkCount[RED] + darkCount[BLACK]; }
    bool king_hidden(Color c) const { return urn[c][KING_SLOT] > 0; }
    int hidden_kings() const { return urn[RED][KING_SLOT] + urn[BLACK][KING_SLOT]; }
    bool king_gone(Color c) const { return kingSq[c] < 0 && !king_hidden(c); }  // taken: the game is over
    bool game_over() const { return king_gone(RED) || king_gone(BLACK); }
    // The weight of p among what one of d face-down pieces can be, all hidden kings being under these d: it is p with
    // probability draw_weight(p, d) / draw_total(d). d >= hidden_kings(), d > 0.
    int draw_weight(Piece p, int d) const {
        const int k = hidden_kings(), n = urn[color_of(p)][type_slot(type_of(p))];
        if (!k || urnTotal == k) return n;  // no king among them, or nothing else
        return type_of(p) == KING ? n * (urnTotal - k) : (d - k) * n;
    }
    int draw_total(int d) const {
        const int k = hidden_kings();
        return !k || urnTotal == k ? urnTotal : d * (urnTotal - k);
    }

    // Is square k attacked by colour e on a board that differs from this one: the occupancy is occ, e's pieces
    // are E (a subset of occ), and square x (if >= 0) holds a face-up piece of e of type xt? The roles and the
    // face-down set are this position's. The answer of king_attacked on that board.
    bool attacked_bb(Color e, int k, Bitboard occ, Bitboard E, int x = -1, PieceType xt = NO_TYPE) const;
    bool ray_attacked_bb(Color e, int k, int d, Bitboard occ, Bitboard E, int x = -1, PieceType xt = NO_TYPE) const;
    void compute_bitboards();     // the sets from board[]
    bool bitboards_ok() const;    // the sets are those of board[] (tests)
    bool king_attacked(Color c, int k) const;  // false for a king that is face down or was taken (k = -1)
    bool ray_attacked(Color c, int k, int d) const;  // rook / cannon / facing-king attack along one ray
    bool in_check() const { return king_attacked(stm, kingSq[stm]); }
    // Base moves (no reveal) by the movement of the pieces: the king may be left open, the enemy king and own
    // face-down pieces can be taken. Captures only for quiescence.
    int gen_moves(Move* list) const;
    template <bool CAP> int gen(Move* list) const;
    int gen_captures(Move* list) const;
    // The mover's king cannot be taken after the base move m, a face-down mover not yet revealed.
    bool safe(Move m) const;
    // Whether a move by a face-up piece leaves the enemy king in check (false for face-down movers).
    bool gives_check(Move m) const;
    // Square attacked by `by` (king-centric test; adequate for capture safety heuristics).
    bool attacked(Color by, int s) const { return king_attacked(~by, s); }
    // The side to move is bound by the 10-move limit: it has made 10 quiet moves in a row and has a reveal or a
    // capture that is safe. Then it may only reveal or capture (unsafe ones are accepted too).
    bool bound() const;
    int gen_legal(Move* list) const;       // the moves the rules accept
    int filter_legal(Move* list, int n, bool isBound) const;  // of gen_moves, given bound()
    bool has_move() const;                 // else the side to move has lost (the 10-move limit does not matter)

    // The search may hand do_move the gives_check(m) it has already worked out for a face-up mover m of this
    // position that is safe; do_move then takes it as the new side's check flag, and the mover's king as not open,
    // and saves its own tests. The hint is matched by the move, the key and the length of the history.
    void check_hint(Move m, bool givesCheck) {
        hintMove = m;
        hintKey = key;
        hintLen = uint32_t(keyHist.size());
        hintVal = givesCheck;
    }
    // m must carry a reveal type when the mover is face down.
    void do_move(Move m, StateInfo& st);
    // The key of the hash table: the own counters matter there, a repetition does not look at them.
    uint64_t tt_key() const { return key ^ T.zOwn[0][ownQuiet[0]] ^ T.zOwn[1][ownQuiet[1]]; }
    uint64_t key_after(Move m) const;  // the key after do_move(m) (m carries the reveal for a face-down mover)
    uint64_t tt_key_after(Move m) const;
    void undo_move(Move m, const StateInfo& st);
    void do_null(StateInfo& st);
    void undo_null(const StateInfo& st);

    // The loop from the last earlier occurrence of this position, judged as if this were the third one: 0: none,
    // 1: draw, 2: side to move wins, 3: side to move loses. When this is the third occurrence it is the verdict.
    int repetition_status() const;
    int occurrences() const;  // of this position since the last reveal or capture, this one included
    // m makes the 80th quiet move or repeats a position: the game may end before the opponent can answer.
    bool may_end_game(Move m) const;
    std::bitset<NUM_SQ> chase_threats(Color actor) const;  // enemy squares actor threatens under the chase rule
    bool has_major(Color c) const;
    uint64_t compute_key() const;
    int compute_urn_mean() const;  // urnMean from urn
    bool valid(std::string* error = nullptr) const;

private:
    Move hintMove = MOVE_NONE;
    uint64_t hintKey = 0;
    uint32_t hintLen = 0;
    bool hintVal = false;
    int chase_verdict(int first) const;
    void bb_put(int s, Piece p) {
        const Color c = color_of(p);
        const PieceType t = type_of(p);
        const Bitboard b = sq_bb(s);
        occBB |= b;
        byColorBB[c] |= b;
        if (t == DARK) { darkBB |= b; byRoleBB[T.darkRole[c][s]] |= b; }
        else byRoleBB[t] |= b;
    }
    void bb_clear(int s, Piece p) {
        const Color c = color_of(p);
        const PieceType t = type_of(p);
        const Bitboard b = ~sq_bb(s);
        occBB &= b;
        byColorBB[c] &= b;
        if (t == DARK) { darkBB &= b; byRoleBB[T.darkRole[c][s]] &= b; }
        else byRoleBB[t] &= b;
    }
    // Bitboard delta of a move from -> to by pc, which stands on to as np (another piece, perhaps of the other
    // colour, if pc is face down), taking cap (an own face-down piece perhaps); applied by do_move and again (XOR
    // is its own inverse) by undo_move.
    void bb_move(int from, int to, Piece pc, Piece np, Piece cap) {
        const Bitboard bf = sq_bb(from), bt = sq_bb(to);
        if (cap) {
            const Color cc = color_of(cap);
            byColorBB[cc] ^= bt;
            if (type_of(cap) == DARK) { darkBB ^= bt; byRoleBB[T.darkRole[cc][to]] ^= bt; }
            else byRoleBB[type_of(cap)] ^= bt;
            occBB ^= bf;
        } else occBB ^= bf | bt;
        const Color us = color_of(pc);
        byColorBB[us] ^= bf;
        byColorBB[color_of(np)] ^= bt;
        if (type_of(pc) == DARK) { darkBB ^= bf; byRoleBB[T.darkRole[us][from]] ^= bf; }
        else byRoleBB[type_of(pc)] ^= bf;
        byRoleBB[type_of(np)] ^= bt;
    }
    void count_own(Color us, bool progress) {  // the own counters after a move of us; darkCount is up to date
        ownQuiet[us] = progress ? 0 : int8_t(ownQuiet[us] < OWN_QUIET_LIMIT ? ownQuiet[us] + 1 : OWN_QUIET_LIMIT);
        for (int c = 0; c < 2; ++c)
            if (!darkCount[c]) ownQuiet[c] = 0;  // also when the enemy took its last face-down piece
    }
    void add_piece(int s, Piece p);
    void remove_piece(int s);
    void move_piece(int from, int to);
};

std::string move_str(Move m);
Move parse_move_coords(const std::string& s);
char piece_char(Piece p);

extern const char* START_FEN;

}  // namespace stonefish
