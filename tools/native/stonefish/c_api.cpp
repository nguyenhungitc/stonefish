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

#include "stonefish/c_api.h"
#include "stonefish/referee.hpp"

#include <algorithm>
#include <exception>
#include <memory>
#include <stdexcept>
#include <string_view>

namespace referee = stonefish::referee;

struct stonefish_game {
    referee::Game game;
};

namespace {
void copy_text(std::string_view text, char* buffer, std::size_t capacity) {
    if (buffer == nullptr || capacity == 0) return;
    const auto count = std::min(text.size(), capacity - 1);
    std::copy_n(text.begin(), count, buffer);
    buffer[count] = '\0';
}
int put_text(std::string_view text, char* buffer, std::size_t capacity) {
    if (buffer == nullptr || capacity <= text.size()) return STONEFISH_BUFFER_TOO_SMALL;
    copy_text(text, buffer, capacity);
    return STONEFISH_OK;
}
template <typename Function>
int guarded(char* error, std::size_t capacity, Function operation) noexcept {
    copy_text("", error, capacity);
    try {
        return operation();
    } catch (const std::logic_error& failure) {  // invalid_argument, out_of_range
        copy_text(failure.what(), error, capacity);
        return STONEFISH_INVALID;
    } catch (const std::exception& failure) {
        copy_text(failure.what(), error, capacity);
        return STONEFISH_INTERNAL;
    } catch (...) {
        copy_text("unknown failure of the referee", error, capacity);
        return STONEFISH_INTERNAL;
    }
}
template <typename... Pointers>
void need(const Pointers*... pointers) {
    if (((pointers == nullptr) || ...)) throw std::invalid_argument("null argument");
}
referee::Viewer viewer_of(int viewer) {
    if (viewer < 0 || viewer > 3) throw std::invalid_argument("the viewer is 0 to 3");
    return static_cast<referee::Viewer>(viewer);
}
}  // namespace

extern "C" {
int stonefish_abi_version(void) { return 2; }

int stonefish_game_create(const char* fen, stonefish_game** output, char* error, size_t error_capacity) {
    return guarded(error, error_capacity, [&]() -> int {
        need(output);
        *output = std::make_unique<stonefish_game>(stonefish_game{referee::Game(fen ? std::string_view(fen) : referee::START_FEN)}).release();
        return STONEFISH_OK;
    });
}

void stonefish_game_destroy(stonefish_game* game) { delete game; }

int stonefish_game_play(stonefish_game* game, const char* move, int* verdict, char* error, size_t error_capacity) {
    return guarded(error, error_capacity, [&]() -> int {
        need(game, move, verdict);
        *verdict = static_cast<int>(game->game.play(move));
        return STONEFISH_OK;
    });
}

int stonefish_game_legal_moves(const stonefish_game* game, uint16_t* moves, size_t capacity, size_t* count, char* error,
                        size_t error_capacity) {
    return guarded(error, error_capacity, [&]() -> int {
        need(game, moves, count);
        const auto legal = game->game.legal_moves();
        *count = legal.size();
        if (legal.size() > capacity) return STONEFISH_BUFFER_TOO_SMALL;
        std::transform(legal.begin(), legal.end(), moves,
                       [](referee::Move m) { return static_cast<std::uint16_t>(m.from * 90 + m.to); });
        return STONEFISH_OK;
    });
}

int stonefish_game_state(const stonefish_game* game, stonefish_state* state, char* error, size_t error_capacity) {
    return guarded(error, error_capacity, [&]() -> int {
        need(game, state);
        const auto& position = game->game.position();
        const auto outcome = game->game.outcome();
        *state = {};
        state->side = position.turn() == referee::Color::Red ? 0 : 1;
        state->over = outcome.over() ? 1 : 0;
        state->winner = outcome.winner;
        state->quiet = game->game.quiet();
        state->red_quiet = position.own_quiet(referee::Color::Red);
        state->black_quiet = position.own_quiet(referee::Color::Black);
        state->check = position.capturable(position.turn()) ? 1 : 0;
        state->mover_exposed = position.capturable(referee::opposite(position.turn())) ? 1 : 0;
        state->plies = static_cast<std::uint32_t>(game->game.plies());
        return put_text(referee::reason_name(outcome.reason), state->reason, sizeof state->reason);
    });
}

int stonefish_game_fen(const stonefish_game* game, int viewer, char* text, size_t capacity, char* error, size_t error_capacity) {
    return guarded(error, error_capacity, [&]() -> int {
        need(game);
        return put_text(game->game.fen(viewer_of(viewer)), text, capacity);
    });
}

int stonefish_game_record(const stonefish_game* game, size_t ply, int viewer, char* text, size_t capacity, char* error,
                   size_t error_capacity) {
    return guarded(error, error_capacity, [&]() -> int {
        need(game);
        return put_text(game->game.record(ply, viewer_of(viewer)), text, capacity);
    });
}

int stonefish_threats(const char* board, size_t length, int side, int red_home, int black_home, uint8_t* threats, char* error,
               size_t error_capacity) {
    return guarded(error, error_capacity, [&]() -> int {
        need(board, threats);
        if (length != 90 || side < 0 || side > 1) throw std::invalid_argument("expected 90 cells and side 0 or 1");
        for (const int home : {red_home, black_home})
            if (home < -1 || home >= 90) throw std::invalid_argument("a reveal square is 0 to 89, or -1");
        referee::Board cells{};
        std::transform(board, board + 90, cells.begin(), referee::letter_piece);
        const auto actor = side == 0 ? referee::Color::Red : referee::Color::Black;
        const auto squares = referee::Position(cells, actor, {}, {red_home, black_home}).threats(actor);
        for (std::size_t s = 0; s < 90; ++s) threats[s] = squares[s] ? 1 : 0;
        return STONEFISH_OK;
    });
}

int stonefish_perft(const stonefish_game* game, int depth, uint64_t* paths, char* error, size_t error_capacity) {
    return guarded(error, error_capacity, [&]() -> int {
        need(game, paths);
        if (depth < 0 || depth > 8) throw std::invalid_argument("the perft depth is 0 to 8");
        *paths = referee::perft_roles(game->game.position(), depth);
        return STONEFISH_OK;
    });
}
}  // extern "C"
