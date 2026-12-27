/*
  Chaotic, a UCI chaotic jieqi engine
  Copyright (C) 2026 The Chaotic developers (see AUTHORS file)

  Chaotic is free software: you can redistribute it and/or modify
  it under the terms of the GNU General Public License as published by
  the Free Software Foundation, either version 3 of the License, or
  (at your option) any later version.

  Chaotic is distributed in the hope that it will be useful,
  but WITHOUT ANY WARRANTY; without even the implied warranty of
  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
  GNU General Public License for more details.

  You should have received a copy of the GNU General Public License
  along with this program.  If not, see <http://www.gnu.org/licenses/>.
*/

#ifndef CHAOTIC_C_API_H
#define CHAOTIC_C_API_H
#include <stddef.h>
#include <stdint.h>
#if defined(_WIN32)
# if defined(CHAOTIC_BUILD_DLL)
#  define CHAOTIC_API __declspec(dllexport)
# else
#  define CHAOTIC_API __declspec(dllimport)
# endif
#else
# define CHAOTIC_API __attribute__((visibility("default")))
#endif
#ifdef __cplusplus
extern "C" {
#endif

/* The referee of chaotic jieqi for tools/chaotic/referee.py. Squares are rank * 9 + file, rank 0 on Red's side; a move is
 * from * 90 + to; sides are 0 Red, 1 Black; viewers are 0 the referee (the true pool: never for a player), 1 Red,
 * 2 Black, 3 a spectator. Functions return CHAOTIC_OK or an error, whose text goes to `error` (caller-owned). Text outputs
 * are zero-terminated. A handle has one owner and one thread. */
enum { CHAOTIC_OK = 0, CHAOTIC_INVALID = 1, CHAOTIC_BUFFER_TOO_SMALL = 2, CHAOTIC_INTERNAL = 3 };
/* The verdicts of chaotic_game_play. Unless it is CHAOTIC_ACCEPTED, the game is unchanged. */
enum { CHAOTIC_ACCEPTED = 0, CHAOTIC_GAME_OVER = 1, CHAOTIC_BAD_TEXT = 2, CHAOTIC_ILLEGAL_MOVE = 3, CHAOTIC_BAD_LETTERS = 4 };
typedef struct chaotic_game chaotic_game;
typedef struct chaotic_state {
    int32_t side, over, winner; /* winner: 1 Red, 2 Black, 0 a draw or not over */
    int32_t quiet, red_quiet, black_quiet;
    int32_t check;              /* the side to move is in check */
    int32_t mover_exposed;      /* the side that just moved left its king capturable */
    uint32_t plies;
    char reason[24];            /* "king-captured", ...; empty while the game is on */
} chaotic_state;

CHAOTIC_API int chaotic_abi_version(void);
/* fen NULL: the start position. */
CHAOTIC_API int chaotic_game_create(const char* fen, chaotic_game** output, char* error, size_t error_capacity);
CHAOTIC_API void chaotic_game_destroy(chaotic_game* game);
CHAOTIC_API int chaotic_game_play(chaotic_game* game, const char* move, int* verdict, char* error, size_t error_capacity);
CHAOTIC_API int chaotic_game_legal_moves(const chaotic_game* game, uint16_t* moves, size_t capacity, size_t* count, char* error,
                                  size_t error_capacity);
CHAOTIC_API int chaotic_game_state(const chaotic_game* game, chaotic_state* state, char* error, size_t error_capacity);
CHAOTIC_API int chaotic_game_fen(const chaotic_game* game, int viewer, char* text, size_t capacity, char* error,
                          size_t error_capacity);
CHAOTIC_API int chaotic_game_record(const chaotic_game* game, size_t ply, int viewer, char* text, size_t capacity, char* error,
                             size_t error_capacity);
/* For the tests. board: 90 letters, rank 0 first, '.' for an empty square. red_home, black_home: where the kings were
 * revealed, -1 while face down. threats: 90 cells set to 0 or 1. */
CHAOTIC_API int chaotic_threats(const char* board, size_t length, int side, int red_home, int black_home,
                           uint8_t* threats, char* error, size_t error_capacity);
CHAOTIC_API int chaotic_perft(const chaotic_game* game, int depth, uint64_t* paths, char* error, size_t error_capacity);

#ifdef __cplusplus
}
#endif
#endif
