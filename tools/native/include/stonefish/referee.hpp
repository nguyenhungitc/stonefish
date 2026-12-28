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

#pragma once

#include <array>
#include <bitset>
#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

// The referee of chaotic jieqi (docs/rules.md), written independently of the engine (src/) and of
// docs/rules_reference.py, which decides when they disagree. Plain array board, made to be read, not to be fast.
// Two layers: Position knows only what is on the board and the counters; Game adds the pool, the history and the
// end of the game.
namespace stonefish::referee {

// The constants of the variant (docs/rules.md, sections 6 to 8).
inline constexpr int OWN_QUIET_LIMIT = 10;   // moves in a row without a reveal or a capture, per side
inline constexpr int REPETITION_LIMIT = 3;   // occurrence of a position that is judged
inline constexpr int QUIET_LIMIT = 80;       // quiet moves of both sides together that draw
inline constexpr std::string_view START_FEN =
    "xxxxxxxxx/9/1x5x1/x1x1x1x1x/9/9/X1X1X1X1X/1X5X1/9/XXXXXXXXX w R2A2C2P5N2B2K1r2a2c2p5n2b2k1 0 1 0 0 - -";

enum class Color : std::uint8_t { Red, Black };
enum class Kind : std::uint8_t { Empty, King, Rook, Advisor, Cannon, Soldier, Horse, Elephant, Dark };
constexpr Color opposite(Color c) { return c == Color::Red ? Color::Black : Color::Red; }
constexpr std::size_t index(Color c) { return c == Color::Red ? 0U : 1U; }

struct Piece {
    Kind kind = Kind::Empty;
    Color color = Color::Red;  // Red for an empty square, so that boards compare equal
    bool operator==(const Piece&) const = default;
    bool empty() const { return kind == Kind::Empty; }
    bool dark() const { return kind == Kind::Dark; }
    bool is(Kind k, Color c) const { return kind == k && color == c; }
};
struct Move {
    int from = 0;
    int to = 0;
    bool operator==(const Move&) const = default;
};
using Squares = std::bitset<90>;
using Board = std::array<Piece, 90>;  // square = rank * 9 + file, rank 0 on Red's side

char piece_letter(Piece piece);  // '.' for an empty square
Piece letter_piece(char letter);  // throws std::invalid_argument
std::string square_name(int square);
// The role of a face-down piece on a start square of its side (King on e0 and e9); Empty anywhere else.
Kind start_role(Color color, int square);
bool home_palace(Color color, int square);
// The palace of a king revealed on `home`: the 3 x 3 squares around it, shifted onto the board. home -1: none.
bool in_palace(int home, int square);
using Homes = std::array<int, 2>;  // the squares where the kings were revealed, -1 while face down

class Position {
public:
    Position(const Board& board, Color turn, std::array<int, 2> own_quiet = {}, Homes homes = {-1, -1});
    const Board& board() const { return board_; }
    Color turn() const { return turn_; }
    int own_quiet(Color c) const { return own_quiet_[index(c)]; }
    const Homes& homes() const { return homes_; }

    // Every move by the movement of the pieces: also those that lose the king and those that take an own face-down
    // piece. The 10-move limit is not applied.
    std::vector<Move> moves() const;
    // The moves the referee accepts: moves() under the 10-move limit.
    std::vector<Move> legal_moves() const;
    bool progresses(Move move) const;     // reveals or captures
    bool capturable(Color king) const;    // the enemy can take this king now; false while it is face down
    bool safe(Move move) const;           // after the move, before the reveal, the mover's king is not capturable
    int dark_count(Color c) const;
    // Enemy pieces that `actor` threatens in the sense of the chase rule (docs/rules.md, section 7).
    Squares threats(Color actor) const;
    // Make a move of moves(): `landed` is what stands on the target afterwards (the revealed piece, in its own
    // colour, for a face-down mover). Passes the turn, updates the own counters and sets the palace of a revealed king.
    void make(Move move, Piece landed);

private:
    Board board_;
    Color turn_;
    std::array<int, 2> own_quiet_;
    Homes homes_;
    bool reaches(int from, int to) const;
};

// Paths from the position when every face-down piece is the piece of its start square; taking a king ends a path and
// the counters are ignored (docs/engine.md: 50 / 2,488 / 119,536).
std::uint64_t perft_roles(const Position& position, int depth);

enum class Reason : int { None, KingCaptured, OwnKingCaptured, Stalemate, PerpetualCheck, PerpetualChase, RepetitionLoss, Repetition,
                          MoveLimit };
std::string_view reason_name(Reason reason);  // the names of the server: "king-captured", ...
struct Outcome {
    int winner = 0;  // 1 Red, 2 Black, 0 a draw or no result yet
    Reason reason = Reason::None;
    bool over() const { return reason != Reason::None; }
};

enum class Viewer : int { Referee, Red, Black, Spectator };
enum class Verdict : int { Accepted, GameOver, BadText, IllegalMove, BadLetters };

// One game with the true pool. Never send fen(Viewer::Referee) or record(i, Viewer::Referee) to a player.
class Game {
public:
    explicit Game(std::string_view fen = START_FEN);  // throws std::invalid_argument
    // A move with all its letters, read by position: "a0a1r", "b2b9nR", "e0d0n". Unless Accepted, nothing changes.
    Verdict play(std::string_view text);
    const Position& position() const { return position_; }
    std::vector<Move> legal_moves() const;  // none once the game is over
    Outcome outcome() const { return outcome_; }
    int quiet() const { return quiet_; }
    std::size_t plies() const { return played_.size(); }
    std::string fen(Viewer viewer) const;
    std::string record(std::size_t ply, Viewer viewer) const;  // hides a captured piece this viewer did not see

private:
    using Pool = std::array<std::array<int, 7>, 2>;  // [colour][Rook, Advisor, Cannon, Soldier, Horse, Elephant, King]
    struct Played {
        std::string text;
        Color mover;
        Piece captured_dark;  // Empty unless a face-down piece was taken
    };
    struct Snapshot {
        Position position;       // before the move
        Move move;
        bool new_king_threat;    // the move made the enemy king capturable
    };
    Position position_;
    Pool pool_{};
    int quiet_ = 0;
    std::uint64_t first_ply_ = 0;
    std::vector<Played> played_;
    std::vector<Snapshot> since_progress_;  // the quiet moves since the last reveal or capture
    Outcome outcome_;

    static bool hidden(const Played& played, Viewer viewer);
    Outcome judge(Color mover, Piece taken) const;
    Outcome judge_repetition(Color mover) const;  // None before the third occurrence
};

}  // namespace stonefish::referee
