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

// The threats of the perpetual-chase rule (docs/rules.md, section 7). Every face-down piece is taken as the piece of
// its start square, without its limits (palace, own half): it threatens, is threatened and protects as that piece.
// The one on a king square stays Dark here: it neither threatens nor is threatened, protects like a king at home, and
// is not a king that can be exposed.
namespace stonefish::referee {
namespace {
int file(int s) { return s % 9; }
int rank(int s) { return s / 9; }
int sign(int v) { return (v > 0) - (v < 0); }

class ChaseBoard {
public:
    ChaseBoard(const Board& board, const Homes& homes) : board_(board), homes_(homes) {
        for (int s = 0; s < 90; ++s)
            if (at(s).dark() && start_role(at(s).color, s) != Kind::King) set(s, {start_role(at(s).color, s), at(s).color});
    }

    Squares threats(Color actor) const {
        const Pins pins = find_pins(actor);
        Squares result;
        for (int to = 0; to < 90; ++to) {
            const Piece victim = at(to);
            if (victim.empty() || victim.color == actor || victim.kind == Kind::King || victim.dark()) continue;
            for (int from = 0; from < 90; ++from)
                if (at(from).color == actor && threatens(from, to, pins)) {
                    result.set(static_cast<std::size_t>(to));
                    break;
                }
        }
        return result;
    }

private:
    struct Pins {
        Squares pinned, pinners;
    };
    Board board_;
    Homes homes_;

    Piece at(int s) const { return board_[static_cast<std::size_t>(s)]; }
    void set(int s, Piece p) { board_[static_cast<std::size_t>(s)] = p; }

    static bool major(Kind k) { return k == Kind::Rook || k == Kind::Horse || k == Kind::Cannon; }

    bool threatens(int from, int to, const Pins& pins) const {
        const Piece piece = at(from), victim = at(to);
        if (piece.empty() || piece.dark() || piece.kind == Kind::King || piece.kind == Kind::Soldier) return false;
        if (pins.pinned[static_cast<std::size_t>(from)]) {  // a pinned piece threatens only what pins it
            if (!pins.pinners[static_cast<std::size_t>(to)]) return false;
        } else if (victim.kind == Kind::Soldier && (victim.color == Color::Red ? rank(to) <= 4 : rank(to) >= 5)) {
            return false;  // a soldier that has not crossed the river
        }
        if (!captures(from, to)) return false;
        if ((piece.kind == Kind::Horse || piece.kind == Kind::Cannon) && victim.kind == Kind::Rook) return true;
        if ((piece.kind == Kind::Advisor || piece.kind == Kind::Elephant) && major(victim.kind)) return true;
        const ChaseBoard after = moved(from, to);
        for (int s = 0; s < 90; ++s)  // protected: the capturer can be recaptured
            if (!after.at(s).empty() && after.at(s).color == victim.color && after.captures(s, to)) return false;
        return piece.kind != victim.kind || !captures(to, from);  // an offer to trade
    }

    ChaseBoard moved(int from, int to) const {
        ChaseBoard next = *this;
        next.set(to, at(from));
        next.set(from, {});
        return next;
    }

    // Take `to` right away without leaving the own king capturable.
    bool captures(int from, int to) const {
        return reaches(from, to) && !moved(from, to).exposed(at(from).color);
    }

    int count_between(int a, int b) const {
        if (a == b || (file(a) != file(b) && rank(a) != rank(b))) return -1;
        const int step = sign(file(b) - file(a)) + 9 * sign(rank(b) - rank(a));
        int count = 0;
        for (int s = a + step; s != b; s += step) count += !at(s).empty();
        return count;
    }

    // Captures only: `to` is occupied. Facing kings are handled in exposed().
    bool reaches(int from, int to) const {
        const Color color = at(from).color;
        const int dx = file(to) - file(from), dy = rank(to) - rank(from);
        const int ax = std::abs(dx), ay = std::abs(dy);
        switch (at(from).kind) {
        case Kind::King: return ax + ay == 1 && in_palace(homes_[index(color)], to);
        case Kind::Dark: return ax + ay == 1 && home_palace(color, to);
        case Kind::Rook: return count_between(from, to) == 0;
        case Kind::Cannon: return count_between(from, to) == 1;
        case Kind::Horse: return ax * ay == 2 && at(from + (ax == 2 ? sign(dx) : 9 * sign(dy))).empty();
        case Kind::Elephant: return ax == 2 && ay == 2 && at((from + to) / 2).empty();
        case Kind::Advisor: return ax == 1 && ay == 1;
        case Kind::Soldier:
            return (dx == 0 && dy == (color == Color::Red ? 1 : -1)) ||
                   (dy == 0 && ax == 1 && (color == Color::Red ? rank(from) >= 5 : rank(from) <= 4));
        default: return false;
        }
    }

    int king(Color color) const {
        for (int s = 0; s < 90; ++s)
            if (at(s).is(Kind::King, color)) return s;
        return -1;
    }

    bool exposed(Color color) const {
        const int target = king(color);
        if (target < 0) return false;
        for (int s = 0; s < 90; ++s) {
            if (at(s).empty() || at(s).color == color) continue;
            if (at(s).kind == Kind::King ? count_between(s, target) == 0 : reaches(s, target)) return true;
        }
        return false;
    }

    // Pieces of either side that alone stand between `actor`'s king and an enemy piece that would then attack it (two
    // of them before a cannon), and the enemy pieces that pin a piece of `actor`.
    Pins find_pins(Color actor) const {
        Pins pins;
        const int target = king(actor);
        if (target < 0) return pins;
        std::array<std::vector<int>, 90> paths;
        Squares lines, snipers;  // snipers: all but cannons; they do not screen each other
        for (int s = 0; s < 90; ++s) {
            const Piece piece = at(s);
            if (piece.empty() || piece.color == actor) continue;
            const int dx = file(target) - file(s), dy = rank(target) - rank(s);
            auto& path = paths[static_cast<std::size_t>(s)];
            if (piece.kind == Kind::Rook || piece.kind == Kind::Cannon || piece.kind == Kind::King) {
                if (dx != 0 && dy != 0) continue;
                const int step = sign(dx) + 9 * sign(dy);
                for (int p = s + step; p != target; p += step) path.push_back(p);
            } else if (piece.kind == Kind::Horse && std::abs(dx * dy) == 2) {
                path.push_back(s + (std::abs(dx) == 2 ? sign(dx) : 9 * sign(dy)));
            } else if (piece.kind == Kind::Elephant && std::abs(dx) == 2 && std::abs(dy) == 2) {
                path.push_back((s + target) / 2);
            } else {
                continue;
            }
            lines.set(static_cast<std::size_t>(s));
            if (piece.kind != Kind::Cannon) snipers.set(static_cast<std::size_t>(s));
        }
        for (int s = 0; s < 90; ++s) {
            if (!lines[static_cast<std::size_t>(s)]) continue;
            const bool cannon = at(s).kind == Kind::Cannon;
            std::vector<int> screens;
            for (const int p : paths[static_cast<std::size_t>(s)])
                if (!at(p).empty() && (cannon || !snipers[static_cast<std::size_t>(p)])) screens.push_back(p);
            if (screens.size() != (cannon ? 2U : 1U)) continue;
            for (const int p : screens) {
                pins.pinned.set(static_cast<std::size_t>(p));
                if (at(p).color == actor) pins.pinners.set(static_cast<std::size_t>(s));
            }
        }
        return pins;
    }
};
}  // namespace

Squares Position::threats(Color actor) const { return ChaseBoard(board_, homes_).threats(actor); }

}  // namespace stonefish::referee
