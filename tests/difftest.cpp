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

// Differential test: the engine's rules (Position) against the referee of chaotic jieqi (tools/native/stonefish/), which is
// written independently.
//
//   stonefish_difftest [GAMES] [SEED]
//
//  - GAMES random games, half of them from random positions and with moves back and forth: at every position the
//    legal moves, safe(), the checks, the threats of the chase rule, the counters, the fen (also those of the two
//    players, who do not see everything that is captured) and the end of the game;
//  - do_move / undo_move of every legal move, a face-down mover turning out to be a piece of either colour;
//  - 10 GAMES constructed loops played until the third occurrence, with moves that threaten something preferred;
//  - 20 GAMES fens, most of them damaged: both refuse the same ones;
//  - perft with every face-down piece as that of its start square, from random positions.
#include "position.h"
#include "search.h"

#include <stonefish/referee.hpp>

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <random>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>

using namespace stonefish;

namespace {

using Rng = std::mt19937_64;
using Pair = std::pair<int, int>;

int failures = 0;
bool fail(const std::string& what, const Position& p) {  // false, to be returned
    if (++failures <= 20) std::printf("FAIL %s\n%s\n", what.c_str(), p.pretty().c_str());
    return false;
}

referee::Color side(Color c) { return c == RED ? referee::Color::Red : referee::Color::Black; }
referee::Move ref_move(Move m) { return {from_sq(m), to_sq(m)}; }
int pick(Rng& rng, int n) { return int(rng() % unsigned(n)); }

struct Tally {
    uint64_t positions = 0, moves = 0, bound = 0, open = 0, enemyReveals = 0, ownCaptures = 0, threats = 0;
    uint64_t ends[9] = {}, loops[3][9] = {};
    uint64_t fens = 0, accepted = 0, perfts = 0;
} tally;

// Two pieces drawn from the urn without replacement (NO_PIECE when it runs out). The pool of a fen may hold more pieces
// than there are face-down ones: the hidden kings that are left must then have a face-down piece each, unless a king
// was taken (never with goesOn).
std::pair<Piece, Piece> draw(const Position& p, Move m, Rng& rng, bool goesOn = false) {
    std::vector<Piece> bag;
    for (int o = 0; o < NUM_OUTCOMES; ++o) {
        const Piece q = outcome_piece(RED, o);
        for (int k = 0; k < p.urn[color_of(q)][type_slot(type_of(q))]; ++k) bag.push_back(q);
    }
    bag.resize(std::max<std::size_t>(bag.size(), 2), NO_PIECE);
    const bool dark = p.is_dark_move(m), takesDark = p.takes_dark(m);
    while (true) {
        std::shuffle(bag.begin(), bag.end(), rng);
        const Piece revealed = dark ? bag[0] : NO_PIECE, taken = takesDark ? bag[dark] : NO_PIECE;
        if ((dark && !revealed) || (takesDark && !taken)) continue;
        if (type_of(taken) == KING && goesOn) continue;
        if (type_of(taken) == KING || p.dark_total() - dark - takesDark >= p.hidden_kings() - (type_of(revealed) == KING))
            return {bag[0], bag[1]};
    }
}

// The move with all its letters.
std::string token(const Position& p, Move m, Rng& rng) {
    std::string text = move_str(m);
    const auto [a, b] = draw(p, m, rng);
    const bool dark = p.is_dark_move(m), takesDark = type_of(p.board[to_sq(m)]) == DARK;
    if (dark) text += piece_char(a);
    if (takesDark) text += piece_char(dark ? b : a);
    return text;
}

// A fen with few pieces, so that checks, chases and repetitions are frequent.
std::string random_fen(Rng& rng, int maxPieces, bool counters) {
    std::vector<char> cells(NUM_SQ, '.'), bag;
    std::string homes[2] = {"-", "-"};
    std::size_t hidden = 0;
    for (int c = 0; c < 2; ++c) {  // a king was revealed anywhere and is still in its palace, or is face down
        if (pick(rng, 100) < 30) { ++hidden; continue; }
        const int home = pick(rng, NUM_SQ);
        int s;
        do s = pick(rng, NUM_SQ);
        while (cells[std::size_t(s)] != '.' || !in_king_palace(home, s));
        cells[std::size_t(s)] = "Kk"[c];
        homes[c] = {char('a' + file_of(home)), char('0' + rank_of(home))};
    }
    for (int o = 0; o < NUM_OUTCOMES; ++o)
        for (int k = 0; o % NUM_SLOTS != KING_SLOT && k < URN_INIT[o % NUM_SLOTS]; ++k) bag.push_back(piece_char(outcome_piece(RED, o)));
    std::shuffle(bag.begin(), bag.end(), rng);
    const int pieces = 2 + pick(rng, maxPieces - 1), darkPercent = pick(rng, 3) * 30;
    std::size_t dark[2] = {0, 0};
    for (int i = 0; i < pieces || dark[0] + dark[1] < hidden; ++i) {
        const int s = pick(rng, NUM_SQ);
        if (cells[std::size_t(s)] != '.') continue;
        const Color c = s < 45 ? RED : BLACK;
        if ((i >= pieces || pick(rng, 100) < darkPercent) && T.darkRole[c][s]) {
            if (dark[0] + dark[1] >= bag.size() + hidden) continue;
            cells[std::size_t(s)] = c == RED ? 'X' : 'x';
            ++dark[c];
        } else if (i < pieces && !bag.empty() && bag.size() + hidden > dark[0] + dark[1]) {
            cells[std::size_t(s)] = bag.back();
            bag.pop_back();
        }
    }
    std::string fen;
    for (int r = 9; r >= 0; --r) {
        int empty = 0;
        for (int f = 0; f < 9; ++f) {
            const char ch = cells[std::size_t(make_sq(f, r))];
            if (ch == '.') { ++empty; continue; }
            if (empty) fen += char('0' + empty);
            empty = 0;
            fen += ch;
        }
        if (empty) fen += char('0' + empty);
        if (r) fen += '/';
    }
    fen += pick(rng, 2) ? " w " : " b ";
    for (int c = 0; c < 2; ++c)
        if (homes[c] == "-") bag.push_back("Kk"[c]);
    std::string pool;
    for (const char ch : std::string("RACPNBKracpnbk"))
        if (const auto n = std::count(bag.begin(), bag.end(), ch)) pool += ch + std::to_string(n);
    fen += pool.empty() ? "-" : pool;
    static const int OWN[] = {0, 0, 5, 8, 9, 10, 10}, QUIET[] = {0, 0, 30, 70, 78};
    fen += " " + std::to_string(counters ? QUIET[pick(rng, 5)] : 0) + " " + std::to_string(1 + pick(rng, 60));
    for (int c = 0; c < 2; ++c) fen += " " + std::to_string(counters && dark[c] ? OWN[pick(rng, 7)] : 0);
    return fen + " " + homes[0] + " " + homes[1];
}

std::set<Pair> pairs(const std::vector<referee::Move>& moves) {
    std::set<Pair> out;
    for (const auto m : moves) out.insert({m.from, m.to});
    return out;
}
std::set<Pair> pairs(const Move* list, int n) {
    std::set<Pair> out;
    for (int i = 0; i < n; ++i) out.insert({from_sq(list[i]), to_sq(list[i])});
    return out;
}

// The end of the game as the engine sees it: 0 none, else 1 + winner (1 a draw, 2 Red, 3 Black).
int engine_end(const Position& p) {
    const int mover = p.stm == RED ? 3 : 2, other = 5 - mover;
    if (p.king_gone(p.stm)) return mover;
    if (p.king_gone(~p.stm)) return other;  // the mover took its own face-down king
    if (!p.has_move()) return mover;
    if (p.occurrences() >= 3) {
        const int rs = p.repetition_status();
        return rs == 1 ? 1 : rs == 2 ? other : rs == 3 ? mover : -1;
    }
    return p.quiet >= QUIET_LIMIT ? 1 : 0;
}

bool same_position(const Position& p, const referee::Game& g, bool threats) {
    std::string err;
    if (!p.valid(&err)) return fail("invalid state: " + err, p);
    if (const std::string fen = g.fen(referee::Viewer::Referee); p.fen() != fen) return fail("the referee has " + fen, p);
    const referee::Position& o = g.position();
    ++tally.positions;
    Move list[MAX_MOVES];
    const int all = p.gen_moves(list);
    if (pairs(list, all) != pairs(o.moves())) return fail("moves by the movement of the pieces differ", p);
    bool ok = true;
    for (int i = 0; i < all; ++i) {
        ok = ok && p.safe(list[i]) == o.safe(ref_move(list[i]));
        ok = ok && p.progresses(list[i]) == o.progresses(ref_move(list[i]));
    }
    if (!ok) return fail("safe or progressing moves differ", p);
    std::vector<Pair> captures;
    for (int i = 0; i < all; ++i)
        if (p.is_capture(list[i])) captures.push_back({from_sq(list[i]), to_sq(list[i])});
    Move caps[MAX_MOVES];
    const int nc = p.gen_captures(caps);
    std::vector<Pair> generated;
    for (int i = 0; i < nc; ++i) generated.push_back({from_sq(caps[i]), to_sq(caps[i])});
    if (captures != generated) return fail("gen_captures is not the captures of gen_moves in order", p);
    Move legal[MAX_MOVES];
    const int n = p.gen_legal(legal);
    if (pairs(legal, n) != pairs(o.legal_moves())) return fail("legal moves differ", p);
    if (p.has_move() != (all > 0) || (n > 0) != (all > 0)) return fail("has_move", p);
    tally.bound += p.bound();
    tally.open += p.kingOpen;
    if ((p.checkHist.back() != 0) != o.capturable(side(p.stm)) || p.kingOpen != o.capturable(side(~p.stm)))
        return fail("a king that can be taken is not seen, or the other way round", p);
    if (threats)
        for (const Color c : {RED, BLACK}) {
            const auto mine = p.chase_threats(c);
            tally.threats += mine.count();
            if (mine != o.threats(side(c))) return fail("threats of the chase rule differ", p);
        }
    return true;
}

// Every legal move made and taken back, with a random piece revealed.
bool round_trips(Position& p, const referee::Game& g, Rng& rng) {
    Move legal[MAX_MOVES];
    const int n = p.gen_legal(legal);
    const std::string fen = p.fen();
    const uint64_t key = p.key;
    const referee::Position& o = g.position();
    for (int i = 0; i < n; ++i) {
        Move m = legal[i];
        if (p.takes_dark(m) && p.dark_total() == p.hidden_kings()) continue;  // it takes a king
        const bool dark = p.is_dark_move(m), check = p.gives_check(m), ends = p.may_end_game(m);
        if (dark) m = make_move(from_sq(m), to_sq(m), draw(p, m, rng, true).first);
        const Piece landed = dark ? reveal_of(m) : p.board[from_sq(m)];
        const Color us = p.stm;
        tally.ownCaptures += p.is_capture(m) && color_of(p.board[to_sq(m)]) == us;
        tally.enemyReveals += color_of(landed) != us;
        const uint64_t after = p.key_after(m), ttAfter = p.tt_key_after(m);
        referee::Position next = o;
        next.make(ref_move(m), referee::letter_piece(piece_char(landed)));
        StateInfo st;
        if (!dark && p.safe(m) && rng() % 2) p.check_hint(m, check);
        p.do_move(m, st);
        ++tally.moves;
        std::string err, what;
        if (!p.valid(&err)) what = "invalid state (" + err + ")";
        else if (p.key != after || p.tt_key() != ttAfter) what = "key_after";
        else if (!dark && check != (p.checkHist.back() != 0)) what = "gives_check";
        else if ((p.checkHist.back() != 0) != next.capturable(side(p.stm)) || p.kingOpen != next.capturable(side(us)))
            what = "open kings";
        else if ((p.threatHist.back() != 0) != (next.capturable(side(p.stm)) && !o.capturable(side(p.stm)))) what = "new threat";
        else if (ends != (p.quiet >= QUIET_LIMIT || p.repetition_status() != 0)) what = "may_end_game";
        else if (p.ownQuiet[0] != next.own_quiet(side(RED)) || p.ownQuiet[1] != next.own_quiet(side(BLACK))) what = "own counters";
        for (int s = 0; what.empty() && s < NUM_SQ; ++s)
            if ((p.board[s] ? piece_char(p.board[s]) : '.') != referee::piece_letter(next.board()[std::size_t(s)])) what = "board";
        p.undo_move(m, st);
        if (what.empty() && !p.valid(&err)) what = "undo leaves an invalid state (" + err + ")";
        if (what.empty() && (p.key != key || p.fen() != fen)) what = "undo";
        if (!what.empty()) return fail(what + " after " + move_str(m) + (dark ? std::string(1, piece_char(landed)) : ""), p);
    }
    return true;
}

bool play(Position& p, referee::Game& g, const std::string& text) {
    std::string err;
    const Position before = p;
    const bool mine = p.apply_token(text, &err);
    if (!mine || g.play(text) != referee::Verdict::Accepted) return fail("the move " + text + " is refused: " + err, before);
    const auto outcome = g.outcome();
    const int expected = outcome.over() ? 1 + outcome.winner : 0, end = engine_end(p);
    if (end != expected)
        return fail("after " + text + " the end is " + std::to_string(end) + ", the referee says " + std::to_string(expected) +
                    " " + std::string(referee::reason_name(outcome.reason)), p);
    return true;
}

void random_game(Rng& rng, bool repetitive) {
    const std::string fen = repetitive ? random_fen(rng, 14, true) : std::string(START_FEN);
    Position p, view[2];
    std::string err;
    if (!p.set_fen(fen, &err)) { fail("refused " + fen + ": " + err, p); return; }
    view[RED] = view[BLACK] = p;
    referee::Game g(fen);
    Move last[2] = {MOVE_NONE, MOVE_NONE};
    const bool peaceful = rng() % 2;  // longer games: the kings are spared when there is a choice
    for (int ply = 0; ply < 500; ++ply) {
        if (!same_position(p, g, true) || !round_trips(p, g, rng)) return;
        if (g.outcome().over()) { ++tally.ends[int(g.outcome().reason)]; return; }
        for (const Color c : {RED, BLACK}) {
            const std::string want = g.fen(c == RED ? referee::Viewer::Red : referee::Viewer::Black);
            if (view[c].fen() != want) { fail("a player's fen should be " + want, view[c]); return; }
            if (!view[c].valid(&err)) { fail("a player's state: " + err, view[c]); return; }
        }
        Move legal[MAX_MOVES];
        int n = p.gen_legal(legal);
        if (n == 0) return;  // a fen whose side to move has no move: only the last move ends a game
        if (peaceful)
            if (const int k = int(std::partition(legal, legal + n, [&](Move m) { return p.safe(m) && !p.takes_king(m); }) - legal)) n = k;
        Move m = legal[pick(rng, n)];
        const Move back = last[p.stm] ? make_move(to_sq(last[p.stm]), from_sq(last[p.stm])) : MOVE_NONE;
        const int quiet = int(std::partition(legal, legal + n, [&](Move x) { return !p.progresses(x); }) - legal);
        if (repetitive && quiet && rng() % 10 != 0) {
            m = legal[pick(rng, quiet)];
            if (rng() % 10 < 7 && std::find(legal, legal + quiet, back) != legal + quiet) m = back;
        }
        last[p.stm] = m;
        // Letters that do not fit are refused by both.
        std::string text = token(p, m, rng), wrong = move_str(m);
        for (int k = pick(rng, 4); k > 0; --k) wrong += "RACPNBKracpnbk"[pick(rng, 14)];
        {
            Position c = p;
            referee::Game h = g;
            const bool dark = p.is_dark_move(m);
            const bool unseen = type_of(p.board[to_sq(m)]) == DARK && wrong.size() == std::size_t(4 + dark);
            std::string why;
            const bool mine = c.apply_token(wrong, &why), theirs = h.play(wrong) == referee::Verdict::Accepted;
            // Letters that leave a hidden king without a face-down piece: possible for the referee of a fen alone.
            if (!unseen && mine != theirs && why.find("must be a hidden king") == std::string::npos) { fail("one side refuses " + wrong, p); return; }
        }
        if (!play(p, g, text)) return;
        for (const Color c : {RED, BLACK}) {
            const std::string seen = g.record(g.plies() - 1, c == RED ? referee::Viewer::Red : referee::Viewer::Black);
            if (!view[c].apply_token(seen, &err)) { fail("a player's move " + seen + " is refused: " + err, view[c]); return; }
        }
    }
}

// a b a' b' twice: a third occurrence, when the game does not end before.
bool random_loop(Rng& rng) {
    std::string fen = random_fen(rng, 14, false);
    Position p;
    std::string err;
    if (!p.set_fen(fen, &err)) return fail("refused " + fen + ": " + err, p);
    auto quiet_moves = [&](bool keen) {  // face-up movers; those that threaten something when there are any
        Move legal[MAX_MOVES];
        const int n = p.gen_legal(legal);
        std::vector<Move> all, chosen;
        const auto before = p.chase_threats(p.stm);
        for (int i = 0; i < n; ++i) {
            if (p.progresses(legal[i])) continue;
            all.push_back(legal[i]);
            StateInfo st;
            p.do_move(legal[i], st);
            if (p.threatHist.back() || (p.chase_threats(~p.stm) & ~before).any()) chosen.push_back(legal[i]);
            p.undo_move(legal[i], st);
        }
        return keen && !chosen.empty() ? chosen : all;
    };
    const auto firsts = quiet_moves(rng() % 5 != 0);
    if (firsts.empty()) return false;
    const Move a = firsts[std::size_t(pick(rng, int(firsts.size())))];
    StateInfo st;
    const auto chased = [&] { const auto t = p.chase_threats(p.stm); p.do_move(a, st); return p.chase_threats(~p.stm) & ~t; }();
    auto replies = quiet_moves(rng() % 2);
    std::vector<Move> flights;  // the chased piece or the threatened king moves
    for (const Move m : replies)
        if (chased[std::size_t(from_sq(m))] || (p.checkHist.back() && from_sq(m) == p.kingSq[p.stm])) flights.push_back(m);
    if (!flights.empty() && rng() % 4) replies = flights;
    p.undo_move(a, st);
    if (replies.empty()) return false;
    const Move b = replies[std::size_t(pick(rng, int(replies.size())))];
    std::vector<Move> line;
    for (const Move m : {a, b, make_move(to_sq(a), from_sq(a)), make_move(to_sq(b), from_sq(b))}) line.push_back(m);
    if (rng() % 2) {  // begin the loop at the other side's move
        p.do_move(a, st);
        fen = p.fen();
        for (const char* tail : {" 1 "}) fen.replace(fen.find(tail, fen.find(' ', fen.find(' ') + 1)), 3, " 0 ");
        const std::string homes = fen.substr(fen.rfind(' ', fen.rfind(' ') - 1));
        for (int k = 0; k < 4; ++k) fen.erase(fen.rfind(' '));
        fen += " 0 0" + homes;
        if (!p.set_fen(fen, &err)) return fail("refused " + fen + ": " + err, p);
        std::rotate(line.begin(), line.begin() + 1, line.end());
    }
    referee::Game g(fen);
    for (int k = 0; k < 8; ++k) {
        const Move m = line[std::size_t(k % 4)];
        Move legal[MAX_MOVES];
        const int n = p.gen_legal(legal);
        if (std::find(legal, legal + n, m) == legal + n) return false;
        if (!play(p, g, move_str(m))) return false;
        if (g.outcome().over()) break;
    }
    if (!g.outcome().over()) return false;
    ++tally.loops[g.outcome().winner][int(g.outcome().reason)];
    return true;
}

// The same fens are accepted, apart from hidden kings without a face-down piece, which only the referee takes, and r for w.
void random_fens(Rng& rng) {
    std::string fen = rng() % 4 ? random_fen(rng, 32, true) : std::string(START_FEN);
    static const std::string ALPHABET = "KRNBACPXkrnbacpx0123456789/ -wbdi";
    for (int k = pick(rng, 4); k > 0 && !fen.empty(); --k) {
        const std::size_t i = std::size_t(pick(rng, int(fen.size())));
        const char ch = ALPHABET[std::size_t(pick(rng, int(ALPHABET.size())))];
        switch (pick(rng, 4)) {
        case 0: fen[i] = ch; break;
        case 1: fen.insert(i, 1, ch); break;
        case 2: fen.erase(i, 1); break;
        default: std::swap(fen[i], fen[std::size_t(pick(rng, int(fen.size())))]); break;
        }
    }
    if (rng() % 8 == 0) {  // a counter or a move number written in an odd way
        static const char* const NUMBERS[] = {"-0", "+0", "00", "007", "-1", "+1", "10", "11", "79", "80", "81", "1x", "0x1", "1.0", "x", "-", "1000000",
                                              "1000001", "2147483647", "2147483648", "99999999999999999999"};
        std::size_t from = 0;
        for (int spaces = 3 + pick(rng, 4); spaces > 0 && from != std::string::npos; --spaces) from = fen.find(' ', from + 1);
        if (from != std::string::npos) {
            const std::size_t to = std::min(fen.find(' ', from + 1), fen.size());
            fen.replace(from + 1, to - from - 1, NUMBERS[pick(rng, int(std::size(NUMBERS)))]);
        }
    }
    ++tally.fens;
    Position p;
    std::string err;
    const bool mine = p.set_fen(fen, &err);
    try {
        const referee::Game g(fen);
        if (!mine) {
            if (err != "fewer face-down pieces than hidden kings") { fail("refused " + fen + ": " + err, Position(p)); }
            return;
        }
        ++tally.accepted;
        // Perft makes the piece on a king square a king: not where its side has another one.
        bool second = false;
        for (const Color c : {RED, BLACK})
            second = second || (p.kingSq[c] >= 0 && p.board[c == RED ? 4 : 85] == make_piece(c, DARK));
        if (same_position(p, g, true) && !second && rng() % 4 == 0) {
            ++tally.perfts;
            if (search::perft(p, 2) != referee::perft_roles(g.position(), 2)) fail("perft 2 differs", p);
        }
    } catch (const std::invalid_argument& e) {
        // The engine separates the fields at any white space, as in a UCI command, and also takes r for Red.
        if (mine && fen.find(" r ") == std::string::npos && fen.find("  ") == std::string::npos && fen.front() != ' ' && fen.back() != ' ')
            fail("accepted " + fen + ", the referee: " + e.what(), p);
    }
}

}  // namespace

int main(int argc, char** argv) {
    const int games = argc > 1 ? std::atoi(argv[1]) : 2000;
    const unsigned seed = argc > 2 ? unsigned(std::atoi(argv[2])) : 12345u;
    search::init();
    Rng rng(seed);
    for (int g = 0; g < games && failures <= 20; ++g) random_game(rng, g % 2 == 1);
    std::printf("games %d positions %llu moves-checked %llu (own captured %llu, enemy revealed %llu) bound %llu king open %llu "
                "threats %llu failures %d\n", games, (unsigned long long)tally.positions, (unsigned long long)tally.moves,
                (unsigned long long)tally.ownCaptures, (unsigned long long)tally.enemyReveals, (unsigned long long)tally.bound,
                (unsigned long long)tally.open, (unsigned long long)tally.threats, failures);
    std::printf("  ends:");
    for (int r = 1; r < 9; ++r)
        std::printf(" %s %llu", std::string(referee::reason_name(referee::Reason(r))).c_str(), (unsigned long long)tally.ends[r]);
    std::printf("\n");
    int loops = 0;
    for (int64_t tries = 0; loops < 10 * games && tries < 400LL * games && failures <= 20; ++tries) loops += random_loop(rng);
    std::printf("loops %d:", loops);
    for (int r = 1; r < 9; ++r)
        for (int w = 0; w < 3; ++w)
            if (tally.loops[w][r])
                std::printf(" %s/%s %llu", std::string(referee::reason_name(referee::Reason(r))).c_str(),
                            w == 0 ? "draw" : w == 1 ? "red" : "black", (unsigned long long)tally.loops[w][r]);
    std::printf(" failures %d\n", failures);
    if (games >= 200)
        for (const auto r : {referee::Reason::PerpetualCheck, referee::Reason::PerpetualChase, referee::Reason::RepetitionLoss})
            for (int w = 1; w < 3; ++w)
                if (!tally.loops[w][int(r)]) {
                    std::printf("FAIL no loop ended with %s for %s: the test is too weak\n",
                                std::string(referee::reason_name(r)).c_str(), w == 1 ? "red" : "black");
                    ++failures;
                }
    for (int i = 0; i < 20 * games && failures <= 20; ++i) random_fens(rng);
    std::printf("fens %llu, accepted %llu, perft 2 of %llu, failures %d\n", (unsigned long long)tally.fens,
                (unsigned long long)tally.accepted, (unsigned long long)tally.perfts, failures);
    Position s;
    s.set_fen(START_FEN);
    const referee::Game start;
    for (int d = 1; d <= 3; ++d) {
        const uint64_t mine = search::perft(s, d), theirs = referee::perft_roles(start.position(), d);
        std::printf("start depth %d: perft %llu", d, (unsigned long long)mine);
        if (d < 3) {  // too many leaves at depth 3
            uint64_t leaves = 0;
            Position c = s;
            const double mass = search::perft_chance(c, d, leaves);
            std::printf(", chance leaves %llu, expected leaves %.4f", (unsigned long long)leaves, mass);
        }
        std::printf("\n");
        if (mine != theirs) { std::printf("FAIL the referee's perft is %llu\n", (unsigned long long)theirs); ++failures; }
    }
    return failures ? 1 : 0;
}
