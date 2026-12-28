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

#include "eval.h"

#include "nnue.h"

#include <algorithm>

namespace stonefish {

int g_darkValue = 50;
EvalWeights g_evalWeights;
const int PieceValue[9] = {0, 0, 900, 400, 230, 230, 450, 100, 0};

namespace {
int mobility_ray(const Position& pos, int s) {
    int n = 0;
    for (int d = 0; d < 4; ++d)
        for (int j = 0; j < T.rayLen[s][d]; ++j) {
            if (pos.board[T.ray[s][d][j]]) break;
            ++n;
        }
    return n;
}

int side_score(const Position& pos, Color c) {
    const EvalWeights& w = g_evalWeights;
    int score = 0;
    const int enemyKing = pos.kingSq[~c];
    for (int i = 0; i < pos.pcount[c]; ++i) {
        const int s = pos.plist[c][i];
        const PieceType t = type_of(pos.board[s]);
        const int rel = c == RED ? rank_of(s) : 9 - rank_of(s);  // 0 = own back rank
        const int centre = 4 - (file_of(s) > 4 ? file_of(s) - 4 : 4 - file_of(s));
        const bool kingLine = enemyKing >= 0 && (file_of(s) == file_of(enemyKing) || rank_of(s) == rank_of(enemyKing));
        switch (t) {
        case ROOK: score += w.rook + w.rookMobility * mobility_ray(pos, s) + (kingLine ? w.rookKingFile : 0); break;
        case CANNON: score += w.cannon + w.cannonMobility * mobility_ray(pos, s) + (kingLine ? w.cannonKingFile : 0); break;
        case HORSE: score += w.horse + w.horseCentre * centre + (rel >= 3 && rel <= 7 ? w.horseMiddle : 0); break;
        case SOLDIER:
            score += w.soldier;
            if (rel >= 5) score += w.soldierCrossed + (rel <= 8 ? w.soldierRank * (rel - 4) : 0) + w.soldierCentre * centre;
            break;
        case ADVISOR: case ELEPHANT:
            score += t == ADVISOR ? w.advisor : w.elephant;
            if (rel <= 2 && centre >= 3) score += w.guard;
            break;
        default: break;
        }
    }
    if (pos.king_hidden(c)) score += w.kingHidden - w.kingScarce * (32 - pos.dark_total()) / std::max(pos.dark_total(), 1);
    // Face-down pieces: the same value for each, plus a share of what the urn holds for this side on average.
    return score + pos.darkCount[c] * (100 * w.dark + w.darkMean * urn_mean_value(pos, c)) / 100;
}
}  // namespace

Value classical_eval(const Position& pos) {
    const int v = side_score(pos, RED) - side_score(pos, BLACK);
    return (pos.stm == RED ? v : -v) + g_evalWeights.tempo;
}

Value evaluate(const Position& pos) {
    if (nnue::loaded()) return nnue::evaluate(pos);
    return classical_eval(pos);
}

}  // namespace stonefish
