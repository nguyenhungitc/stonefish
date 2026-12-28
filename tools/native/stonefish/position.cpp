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

#include "stonefish/referee.hpp"

#include <algorithm>
#include <cstdlib>
#include <stdexcept>

namespace stonefish::referee {
namespace {
constexpr std::string_view LETTERS = ".KRACPNBX";  // in the order of Kind

int file(int s) { return s % 9; }
int rank(int s) { return s / 9; }
int sign(int v) { return (v > 0) - (v < 0); }
bool own_half(Color c, int s) { return c == Color::Red ? rank(s) <= 4 : rank(s) >= 5; }
Piece at(const Board& b, int s) { return b[static_cast<std::size_t>(s)]; }
Piece& at(Board& b, int s) { return b[static_cast<std::size_t>(s)]; }
}  // namespace

bool home_palace(Color c, int s) {
    return file(s) >= 3 && file(s) <= 5 && (c == Color::Red ? rank(s) <= 2 : rank(s) >= 7);
}

bool in_palace(int home, int s) {
    if (home < 0) return false;
    const int left = std::clamp(file(home) - 1, 0, 6), bottom = std::clamp(rank(home) - 1, 0, 7);
    return file(s) >= left && file(s) <= left + 2 && rank(s) >= bottom && rank(s) <= bottom + 2;
}

char piece_letter(Piece piece) {
    const char upper = LETTERS[static_cast<std::size_t>(piece.kind)];
    return piece.empty() || piece.color == Color::Red ? upper : static_cast<char>(upper - 'A' + 'a');
}

Piece letter_piece(char letter) {
    if (letter == '.') return {};
    const bool black = letter >= 'a' && letter <= 'z';
    const auto kind = LETTERS.find(black ? static_cast<char>(letter - 'a' + 'A') : letter);
    if (kind == std::string_view::npos) throw std::invalid_argument("unknown piece letter");
    return {static_cast<Kind>(kind), black ? Color::Black : Color::Red};
}

std::string square_name(int s) { return {static_cast<char>('a' + file(s)), static_cast<char>('0' + rank(s))}; }

Kind start_role(Color color, int s) {
    constexpr std::array<Kind, 9> BACK = {Kind::Rook, Kind::Horse, Kind::Elephant, Kind::Advisor, Kind::King,
                                          Kind::Advisor, Kind::Elephant, Kind::Horse, Kind::Rook};
    const int home = color == Color::Red ? rank(s) : 9 - rank(s);
    if (home == 0) return BACK[static_cast<std::size_t>(file(s))];
    if (home == 2 && (file(s) == 1 || file(s) == 7)) return Kind::Cannon;
    if (home == 3 && file(s) % 2 == 0) return Kind::Soldier;
    return Kind::Empty;
}

Position::Position(const Board& board, Color turn, std::array<int, 2> own_quiet, Homes homes)
    : board_(board), turn_(turn), own_quiet_(own_quiet), homes_(homes) {}

// The piece on `from` moves or captures to `to`, whatever stands there: own face-up pieces are excluded in moves().
bool Position::reaches(int from, int to) const {
    if (from == to) return false;
    const Piece piece = at(board_, from);
    const bool dark = piece.dark();
    const int dx = file(to) - file(from), dy = rank(to) - rank(from);
    const int ax = std::abs(dx), ay = std::abs(dy);
    const auto free = [&](int s) { return at(board_, s).empty(); };
    // Pieces strictly between the two squares, -1 when they are not on one line.
    const auto between = [&] {
        if (dx != 0 && dy != 0) return -1;
        const int step = sign(dx) + 9 * sign(dy);
        int count = 0;
        for (int s = from + step; s != to; s += step) count += !free(s);
        return count;
    };
    switch (dark ? start_role(piece.color, from) : piece.kind) {
    case Kind::King:  // one step in its palace, or along an open file or rank onto the enemy king
        if (dark) return ax + ay == 1 && home_palace(piece.color, to);
        return (ax + ay == 1 && in_palace(homes_[index(piece.color)], to)) ||
               (at(board_, to).is(Kind::King, opposite(piece.color)) && between() == 0);
    case Kind::Rook: return between() == 0;
    case Kind::Cannon: return between() == (free(to) ? 0 : 1);
    case Kind::Horse: return ax * ay == 2 && free(from + (ax == 2 ? sign(dx) : 9 * sign(dy)));
    case Kind::Elephant:
        return ax == 2 && ay == 2 && free((from + to) / 2) && (!dark || own_half(piece.color, to));
    case Kind::Advisor: return ax == 1 && ay == 1 && (!dark || home_palace(piece.color, to));
    case Kind::Soldier:
        return (dx == 0 && dy == (piece.color == Color::Red ? 1 : -1)) ||
               (dy == 0 && ax == 1 && !own_half(piece.color, from));
    default: return false;
    }
}

std::vector<Move> Position::moves() const {
    std::vector<Move> result;
    for (int from = 0; from < 90; ++from) {
        const Piece piece = at(board_, from);
        if (piece.empty() || piece.color != turn_) continue;
        for (int to = 0; to < 90; ++to) {
            const Piece target = at(board_, to);
            const bool blocked = !target.empty() && !target.dark() && target.color == turn_;
            if (!blocked && reaches(from, to)) result.push_back({from, to});
        }
    }
    return result;
}

bool Position::progresses(Move move) const { return at(board_, move.from).dark() || !at(board_, move.to).empty(); }

std::vector<Move> Position::legal_moves() const {
    auto result = moves();
    if (own_quiet(turn_) < OWN_QUIET_LIMIT) return result;
    // Bound only while some reveal or capture keeps the king; then every reveal and capture is accepted.
    const bool bound = std::any_of(result.begin(), result.end(), [&](Move m) { return progresses(m) && safe(m); });
    if (bound) std::erase_if(result, [&](Move m) { return !progresses(m); });
    return result;
}

bool Position::capturable(Color king) const {
    int target = -1;
    for (int s = 0; s < 90; ++s)
        if (at(board_, s).is(Kind::King, king)) target = s;
    if (target < 0) return false;
    for (int s = 0; s < 90; ++s) {
        const Piece piece = at(board_, s);
        if (!piece.empty() && piece.color != king && reaches(s, target)) return true;
    }
    return false;
}

bool Position::safe(Move move) const {
    // The mover only blocks on its target: what it turns out to be cannot matter before the reveal.
    Position after = *this;
    at(after.board_, move.to) = at(board_, move.from);
    at(after.board_, move.from) = {};
    return !after.capturable(turn_);
}

int Position::dark_count(Color c) const {
    return static_cast<int>(std::count(board_.begin(), board_.end(), Piece{Kind::Dark, c}));
}

void Position::make(Move move, Piece landed) {
    int& own = own_quiet_[index(turn_)];
    own = progresses(move) ? 0 : std::min(OWN_QUIET_LIMIT, own + 1);
    if (at(board_, move.from).dark() && landed.kind == Kind::King) homes_[index(landed.color)] = move.to;
    at(board_, move.to) = landed;
    at(board_, move.from) = {};
    for (const Color c : {Color::Red, Color::Black})  // also when the enemy took the last face-down piece
        if (dark_count(c) == 0) own_quiet_[index(c)] = 0;
    turn_ = opposite(turn_);
}

std::uint64_t perft_roles(const Position& position, int depth) {
    const auto moves = position.moves();
    if (depth <= 1) return depth == 1 ? moves.size() : 1;
    std::uint64_t paths = 0;
    for (const Move move : moves) {
        const Piece target = at(position.board(), move.to);
        if ((target.dark() ? start_role(target.color, move.to) : target.kind) == Kind::King) continue;
        Piece landed = at(position.board(), move.from);
        if (landed.dark()) landed.kind = start_role(landed.color, move.from);
        Position next = position;
        next.make(move, landed);
        paths += perft_roles(next, depth - 1);
    }
    return paths;
}

}  // namespace stonefish::referee
