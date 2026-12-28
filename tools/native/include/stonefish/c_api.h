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

#ifndef STONEFISH_C_API_H
#define STONEFISH_C_API_H
#include <stddef.h>
#include <stdint.h>
#if defined(_WIN32)
# if defined(STONEFISH_BUILD_DLL)
#  define STONEFISH_API __declspec(dllexport)
# else
#  define STONEFISH_API __declspec(dllimport)
# endif
#else
# define STONEFISH_API __attribute__((visibility("default")))
#endif
#ifdef __cplusplus
extern "C" {
#endif

/* The referee of chaotic jieqi for tools/stonefish/referee.py. Squares are rank * 9 + file, rank 0 on Red's side; a move is
 * from * 90 + to; sides are 0 Red, 1 Black; viewers are 0 the referee (the true pool: never for a player), 1 Red,
 * 2 Black, 3 a spectator. Functions return STONEFISH_OK or an error, whose text goes to `error` (caller-owned). Text outputs
 * are zero-terminated. A handle has one owner and one thread. */
enum { STONEFISH_OK = 0, STONEFISH_INVALID = 1, STONEFISH_BUFFER_TOO_SMALL = 2, STONEFISH_INTERNAL = 3 };
/* The verdicts of stonefish_game_play. Unless it is STONEFISH_ACCEPTED, the game is unchanged. */
enum { STONEFISH_ACCEPTED = 0, STONEFISH_GAME_OVER = 1, STONEFISH_BAD_TEXT = 2, STONEFISH_ILLEGAL_MOVE = 3, STONEFISH_BAD_LETTERS = 4 };
typedef struct stonefish_game stonefish_game;
typedef struct stonefish_state {
    int32_t side, over, winner; /* winner: 1 Red, 2 Black, 0 a draw or not over */
    int32_t quiet, red_quiet, black_quiet;
    int32_t check;              /* the side to move is in check */
    int32_t mover_exposed;      /* the side that just moved left its king capturable */
    uint32_t plies;
    char reason[24];            /* "king-captured", ...; empty while the game is on */
} stonefish_state;

STONEFISH_API int stonefish_abi_version(void);
/* fen NULL: the start position. */
STONEFISH_API int stonefish_game_create(const char* fen, stonefish_game** output, char* error, size_t error_capacity);
STONEFISH_API void stonefish_game_destroy(stonefish_game* game);
STONEFISH_API int stonefish_game_play(stonefish_game* game, const char* move, int* verdict, char* error, size_t error_capacity);
STONEFISH_API int stonefish_game_legal_moves(const stonefish_game* game, uint16_t* moves, size_t capacity, size_t* count, char* error,
                                  size_t error_capacity);
STONEFISH_API int stonefish_game_state(const stonefish_game* game, stonefish_state* state, char* error, size_t error_capacity);
STONEFISH_API int stonefish_game_fen(const stonefish_game* game, int viewer, char* text, size_t capacity, char* error,
                          size_t error_capacity);
STONEFISH_API int stonefish_game_record(const stonefish_game* game, size_t ply, int viewer, char* text, size_t capacity, char* error,
                             size_t error_capacity);
/* For the tests. board: 90 letters, rank 0 first, '.' for an empty square. red_home, black_home: where the kings were
 * revealed, -1 while face down. threats: 90 cells set to 0 or 1. */
STONEFISH_API int stonefish_threats(const char* board, size_t length, int side, int red_home, int black_home,
                           uint8_t* threats, char* error, size_t error_capacity);
STONEFISH_API int stonefish_perft(const stonefish_game* game, int depth, uint64_t* paths, char* error, size_t error_capacity);

#ifdef __cplusplus
}
#endif
#endif
