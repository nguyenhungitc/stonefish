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

// The search against the rules, on random positions with few pieces:
//
//   stonefish_searchtest [POSITIONS] [SEED]
//
//  - the odds: a move that uncovers something, searched alone, must be worth the mean over what it can uncover, each
//    outcome made on the board, weighted by the number of deals it holds in, and searched by itself. The two differ a
//    little (the search extends and reduces), so the differences are bounded, not zero; a large one must go away when
//    both search deeper, except for a single move;
//  - the mates: a score of mate in one or two, for either side, must hold whatever is uncovered, by trying every move and
//    every outcome, also when a single move is searched; and a king that can be taken for certain is taken.
#include "eval.h"
#include "position.h"
#include "random_fen.h"
#include "search.h"

#include <cmath>
#include <cstdio>
#include <cstdlib>

using namespace stonefish;

namespace {

int failures = 0;

// What the side to move can find after m: the position, and its share of the deals.
struct Outcome {
    Position pos;
    double p;
};
std::vector<Outcome> outcomes(const Position& p, Move m) {
    std::vector<Outcome> list;
    const auto add = [&](Piece reveal, Piece taken, double share) {
        if (share <= 0.0) return;
        Outcome o{p, share};
        std::string error;
        if (!o.pos.apply_observed(m, reveal, taken, &error)) {
            if (++failures <= 20) std::printf("FAIL %s refused (%s)\n%s\n", move_str(m).c_str(), error.c_str(), p.pretty().c_str());
            return;
        }
        list.push_back(std::move(o));
    };
    const auto in_urn = [&](Piece q) { return int(p.urn[color_of(q)][type_slot(type_of(q))]); };
    const bool dark = p.is_dark_move(m);
    const int kings = p.hidden_kings();
    int faceDown = p.dark_total();
    double goesOn = 1.0;
    if (type_of(p.board[to_sq(m)]) == DARK) {
        for (const Color c : {RED, BLACK}) {  // a king falls, whatever takes it: each is under any face-down piece alike
            if (!p.king_hidden(c)) continue;
            const Piece king = make_piece(c, KING);
            Piece any = NO_PIECE;
            for (int o = 0; dark && o < NUM_OUTCOMES; ++o)
                if (const Piece q = outcome_piece(p.stm, o); q != king && in_urn(q) && (!any || type_of(any) == KING)) any = q;
            add(any, king, 1.0 / faceDown);
        }
        if (faceDown == kings) return list;
        goesOn -= double(kings) / faceDown;
        --faceDown;
    }
    if (!dark) add(NO_PIECE, NO_PIECE, goesOn);
    else  // the hidden kings are under the face-down pieces that are left, the other candidates are dealt evenly
        for (int o = 0; o < NUM_OUTCOMES; ++o) {
            const Piece q = outcome_piece(p.stm, o);
            if (!in_urn(q)) continue;
            const double king = 1.0 / faceDown;
            add(q, NO_PIECE, goesOn * (type_of(q) == KING ? king : (1.0 - kings * king) * in_urn(q) / (p.urnTotal - kings)));
        }
    return list;
}
// The end of the game for the side that has just moved: 1 won, -1 lost, 0 the game goes on.
int ended(const Position& p) {
    if (p.king_gone(p.stm)) return 1;
    if (p.king_gone(~p.stm)) return -1;
    return !p.has_move();
}

// The end within so many plies, this move included, whatever is uncovered: the side that makes the move m wins (loses).
bool won_by(const Position& p, Move m, int plies);
bool lost_by(const Position& p, Move m, int plies);
bool won_in(const Position& p, int plies) {
    Move list[MAX_MOVES];
    return std::any_of(list, list + p.gen_legal(list), [&](Move m) { return won_by(p, m, plies); });
}
bool lost_in(const Position& p, int plies) {
    Move list[MAX_MOVES];
    return std::all_of(list, list + p.gen_legal(list), [&](Move m) { return lost_by(p, m, plies); });
}
bool won_by(const Position& p, Move m, int plies) {
    const auto all = outcomes(p, m);
    return std::all_of(all.begin(), all.end(), [&](const Outcome& o) {
        const int end = ended(o.pos);
        return end == 1 || (end == 0 && plies >= 2 && lost_in(o.pos, plies - 1));
    });
}
bool lost_by(const Position& p, Move m, int plies) {
    const auto all = outcomes(p, m);
    return std::all_of(all.begin(), all.end(), [&](const Outcome& o) {
        const int end = ended(o.pos);
        return end == -1 || (end == 0 && plies >= 2 && won_in(o.pos, plies - 1));
    });
}

constexpr Value SATURATED = 10000;
double chanceK = 0.0;  // the option of that name: the scale on which the search takes its means
double expected(Value v) { return 1.0 / (1.0 + std::exp(-std::clamp(v, -SATURATED, SATURATED) / chanceK)); }

Value searched(Searcher& s, const Position& p, int depth, Move only = MOVE_NONE) {
    Limits limits;
    limits.depth = depth;
    if (only != MOVE_NONE) limits.searchMoves.push_back(only);
    return s.go(p, limits, [](const std::string&) {}).score;
}

int mate_plies(Value v) { return std::abs(v) < VALUE_MATE_IN_MAX_PLY ? 0 : VALUE_MATE - std::abs(v); }

void report(const Position& p, const std::string& what) {
    if (++failures <= 20) std::printf("FAIL %s\n%s\n", what.c_str(), p.pretty().c_str());
}
// A score of loss gives the quickest outcome. The others have to be lost as well, sooner or later: by trying every
// move, or, when that takes too long, by a search of their own.
void prove_lost(Searcher& s, const Position& p, const std::vector<Move>& moves, int plies) {
    const auto all = [&](const auto& lost) { return std::all_of(moves.begin(), moves.end(), lost); };
    for (; plies <= 4; plies += 2)
        if (all([&](Move m) { return lost_by(p, m, plies); })) return;
    if (all([&](Move m) {
            const auto deals = outcomes(p, m);
            return std::all_of(deals.begin(), deals.end(), [&](const Outcome& o) {
                const int end = ended(o.pos);
                return end == -1 || (!end && searched(s, o.pos, 8) >= VALUE_MATE_IN_MAX_PLY);
            });
        }))
        return;
    report(p, "not lost: " + (moves.size() == 1 ? move_str(moves[0]) : std::string("every move")));
}
// A reply that uncovers something counts as its quickest loss: a mate in three plies then needs one outcome of every
// reply that loses at once, and the others lost as well, by a search of their own.
bool won_at_quickest(Searcher& s, const Position& p, Move m) {
    const auto all = outcomes(p, m);
    return std::all_of(all.begin(), all.end(), [&](const Outcome& o) {
        if (const int end = ended(o.pos)) return end == 1;
        Move list[MAX_MOVES];
        return std::all_of(list, list + o.pos.gen_legal(list), [&](Move reply) {
            bool atOnce = false;
            for (const Outcome& r : outcomes(o.pos, reply)) {
                const int end = ended(r.pos);
                if (end == 1) return false;
                if (end == -1 || won_in(r.pos, 1)) atOnce = true;
                else if (searched(s, r.pos, 8) < VALUE_MATE_IN_MAX_PLY) return false;
            }
            return atOnce;
        });
    });
}
bool mates_by(Searcher& s, const Position& p, Move m, int plies) {
    return won_by(p, m, plies) || (plies == 3 && won_at_quickest(s, p, m));
}
// The mate that the move m alone was found to give (to run into), if any: it must hold.
bool check_alone(Searcher& s, const Position& p, Move m, Value v) {
    const int plies = mate_plies(v);
    if (!plies || plies > 3) return false;
    if (v < 0) prove_lost(s, p, {m}, plies);
    else if (!mates_by(s, p, m, plies)) report(p, "no mate in " + std::to_string(plies) + " plies by " + move_str(m));
    return true;
}

struct Tally {
    int moves = 0, large = 0;
    double error = 0.0, bias = 0.0, worst = 0.0;
};

}  // namespace

int main(int argc, char** argv) {
    const int positions = argc > 1 ? std::atoi(argv[1]) : 2000;
    const unsigned seed = argc > 2 ? unsigned(std::atoi(argv[2])) : 1u;
    init_tables();
    BB::init();
    search::init();
    for (const Param& param : params())
        if (std::string(param.name) == "ChanceK") chanceK = *param.value;
    Rng rng(seed);
    Searcher searcher(1, 2);
    Tally kinds[3];
    constexpr double MEAN = 0.003, LARGE = 0.05;
    static const char* const NAMES[] = {"no king at stake", "the enemy king may be taken", "the own king may be taken"};
    int mates[4] = {}, single = 0;
    for (int i = 0; i < positions && failures <= 20; ++i) {
        Position p;
        p.set_fen(playable_fen(rng, 10, false));
        Move list[MAX_MOVES];
        const int n = p.gen_legal(list);
        if (!n) continue;
        const Value v = searched(searcher, p, 4);
        const int in = mate_plies(v);
        if (in && in <= 3) {
            ++mates[in];
            if (v < 0) prove_lost(searcher, p, {list, list + n}, in);
            else if (std::none_of(list, list + n, [&](Move m) { return mates_by(searcher, p, m, in); })) report(p, "no mate in " + std::to_string(in) + " plies");
        } else if (std::any_of(list, list + n, [&](Move m) { return p.is_capture(m) && won_by(p, m, 1); })) {
            report(p, "a king that can be taken, searched as " + std::to_string(v));
        }
        std::vector<Move> uncovering;
        for (int k = 0; k < n; ++k)
            if (p.is_dark_move(list[k]) || (p.takes_dark(list[k]) && p.hidden_kings())) uncovering.push_back(list[k]);
        std::shuffle(uncovering.begin(), uncovering.end(), rng);
        int left[3] = {1, 3, 3};
        for (const Move m : uncovering) {
            const int kind = !p.takes_dark(m) || !p.hidden_kings() ? 0 : p.king_hidden(p.stm) ? 2 : 1;
            if (!left[kind]) continue;
            --left[kind];
            const auto all = outcomes(p, m);
            const auto mean = [&](int depth) {
                double e = 0.0;
                for (const Outcome& o : all) {
                    const int end = ended(o.pos);
                    e += o.p * (end ? expected(end * SATURATED) : 1.0 - expected(searched(searcher, o.pos, depth)));
                }
                return e;
            };
            const double e = mean(2);
            const Value alone = searched(searcher, p, 3, m);
            single += check_alone(searcher, p, m, alone);
            double d = expected(alone) - e;
            // One of the two saw something that is beyond the other's horizon: both see it when they look further.
            for (int depth = 6; depth <= 14 && std::abs(d) > 0.02; depth += 4)
                d = expected(searched(searcher, p, depth, m)) - mean(depth - 1);
            Tally& t = kinds[kind];
            ++t.moves;
            t.error += std::abs(d);
            t.bias += d;
            t.worst = std::max(t.worst, std::abs(d));
            t.large += std::abs(d) > LARGE;
        }
    }
    // Rare among random positions: two face-down pieces, the two kings. A capture takes either of them.
    {
        Position p;
        p.set_fen("x8/9/9/9/9/9/9/9/9/X8 w K1k1 0 1 0 0 - -");
        const Value v = searched(searcher, p, 4, make_move(make_sq(0, 0), make_sq(0, 9)));
        if (std::abs(expected(v) - 0.5) > 0.01) report(p, "an even chance, searched as " + std::to_string(v));
        // This one takes the own king in one deal of three, and mates in the others: no mate.
        p.set_fen("6x2/8R/9/3p2xPk/8p/5B3/9/9/9/9 w R1A2C2P4N2B1K1r2a2c2p3n2b2 0 13 0 0 - h7");
        const Value w = searched(searcher, p, 4, make_move(make_sq(7, 6), make_sq(6, 6)));
        if (mate_plies(w)) report(p, "the own king may be taken, searched as " + std::to_string(w));
    }
    for (int k = 0; k < 3; ++k) {
        const Tally& t = kinds[k];
        const double count = std::max(1, t.moves);
        std::printf("odds, %s: moves %d, mean difference %.4f, bias %+.4f, largest %.3f\n", NAMES[k], t.moves, t.error / count,
                    t.bias / count, t.worst);
        if ((t.error - t.worst) / count > MEAN || t.large > 1) {
            std::printf("FAIL a mean difference over %.3f, or %d moves with one over %.2f\n", MEAN, t.large, LARGE);
            ++failures;
        }
        if (positions >= 1000 && !t.moves) {
            std::printf("FAIL no such move: the test is too weak\n");
            ++failures;
        }
    }
    std::printf("mates in 1, 2, 3 plies: %d %d %d, by a single move %d, failures %d\n", mates[1], mates[2], mates[3],
                single, failures);
    return failures ? 1 : 0;
}
