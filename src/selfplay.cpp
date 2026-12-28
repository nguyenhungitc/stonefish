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

// Native self-play data generation. Each game uses a random hidden deal; every side searches its
// own observation (reveals are public, captured face-down identities are seen by the capturer only).
// Output: a header, then a fixed 118-byte TrainRecord per searched position (train/recfile.py describes and reads them).
#include "nnue.h"
#include "search.h"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <mutex>
#include <random>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

namespace stonefish {

#pragma pack(push, 1)
struct TrainRecord {
    uint8_t board[NUM_SQ];  // Piece codes (type | colour << 4)
    uint8_t stm;
    int8_t pool[2][NUM_SLOTS];      // the urn as seen by the side to move, the king last
    int16_t score;                  // search score, side-to-move perspective
    int8_t result;                  // game result, side-to-move perspective: 1 / 0 / -1
    uint8_t flags;                  // 1 in check, 2 best move captures, 4 best move reveals, bits 3-7 depth (max 31)
    uint16_t ply;
    uint16_t move;                  // base move of the search's choice
    uint8_t quiet;                  // plies since the last capture or reveal
    uint8_t ownQuiet[2];            // the own counters of Red and Black (10-move limit)
    int8_t kingHome[2];             // where the kings of Red and Black were revealed, -1 while face down
};
struct RecordHeader {
    char magic[8];
    uint16_t version, recordSize;
    uint8_t variant;  // 2, chaotic jieqi
    uint8_t zero[105];
};
#pragma pack(pop)
static_assert(sizeof(TrainRecord) == 118 && sizeof(RecordHeader) == sizeof(TrainRecord), "record layout");
constexpr RecordHeader RECORD_HEADER = {{'S', 'T', 'O', 'N', 'E', 'R', 'E', 'C'}, 2, sizeof(TrainRecord), 2, {}};

namespace {

struct Config {
    int games = 100;
    int64_t nodes = 5000;
    int depth = 0;
    int threads = 1;
    uint64_t seed = 1;
    int randomPlies = 6;
    int hashMb = 16;
    int maxPly = 600;
    std::string out = "selfplay.bin";
};

uint64_t mix(uint64_t x) {
    x += 0x9E3779B97F4A7C15ull;
    x = (x ^ (x >> 30)) * 0xBF58476D1CE4E5B9ull;
    x = (x ^ (x >> 27)) * 0x94D049BB133111EBull;
    return x ^ (x >> 31);
}

struct Stats {
    std::atomic<int> games{0}, redWins{0}, blackWins{0}, draws{0};
    std::atomic<uint64_t> records{0}, plies{0};
};

// Plays one game; returns result from Red's perspective and appends records.
int play_one(const Config& cfg, uint64_t gameSeed, Searcher* S[2], std::vector<TrainRecord>& recs) {
    std::mt19937_64 rng(gameSeed);
    Position view[2];
    view[RED].set_fen(START_FEN);
    view[BLACK] = view[RED];
    Piece deal[NUM_SQ] = {};  // the 32 pieces of both colours, shuffled over all start squares
    std::vector<Piece> bag;
    for (int o = 0; o < NUM_OUTCOMES; ++o)
        for (int k = 0; k < URN_INIT[o % NUM_SLOTS]; ++k) bag.push_back(outcome_piece(RED, o));
    std::shuffle(bag.begin(), bag.end(), rng);
    for (int s = 0; s < NUM_SQ; ++s)
        if (type_of(view[RED].board[s]) == DARK) { deal[s] = bag.back(); bag.pop_back(); }
    S[0]->clear();
    S[1]->clear();
    const int randomPlies = cfg.randomPlies > 0 ? int(rng() % uint64_t(cfg.randomPlies + 1)) : 0;
    const std::size_t first = recs.size();
    int result = 0;
    Limits lim;
    lim.nodes = cfg.nodes;
    lim.depth = cfg.depth;
    const std::function<void(const std::string&)> quiet = [](const std::string&) {};
    for (int ply = 0;; ++ply) {
        const Color side = view[RED].stm;
        Position& v = view[side];
        Move legal[MAX_MOVES];
        const int n = v.gen_legal(legal);
        if (n == 0) { result = side == RED ? -1 : 1; break; }
        const int rs = v.occurrences() >= 3 ? v.repetition_status() : 0;
        if (rs == 1) { result = 0; break; }
        if (rs == 2) { result = side == RED ? 1 : -1; break; }
        if (rs == 3) { result = side == RED ? -1 : 1; break; }
        if (v.quiet >= QUIET_LIMIT || ply >= cfg.maxPly) { result = 0; break; }
        Move m;
        if (ply < randomPlies) {
            // A random opening move does not leave the king to be taken and takes no face-down piece, which may be a
            // king and end the game, unless every move does.
            const int safe = int(std::partition(legal, legal + n, [&](Move x) { return v.safe(x) && !v.takes_dark(x); }) - legal);
            m = legal[rng() % uint64_t(safe ? safe : n)];
        } else {
            const SearchResult r = S[side]->go(v, lim, quiet);
            m = base_move(r.best);
            TrainRecord rec{};
            for (int s = 0; s < NUM_SQ; ++s) rec.board[s] = v.board[s];
            rec.stm = uint8_t(side);
            for (int c = 0; c < 2; ++c)
                for (int sl = 0; sl < NUM_SLOTS; ++sl) rec.pool[c][sl] = v.urn[c][sl];
            rec.score = int16_t(std::clamp(r.score, -32000, 32000));
            rec.flags = uint8_t((v.checkHist.back() ? 1 : 0) | (v.board[to_sq(m)] ? 2 : 0) | (v.is_dark_move(m) ? 4 : 0) |
                                (std::min(r.depth, 31) << 3));
            rec.ply = uint16_t(ply);
            rec.move = uint16_t(m);
            rec.quiet = uint8_t(std::min<int>(v.quiet, 255));
            for (int c = 0; c < 2; ++c) rec.ownQuiet[c] = uint8_t(v.ownQuiet[c]), rec.kingHome[c] = v.kingHome[c];
            if (r.depth > 0) recs.push_back(rec);  // else the node limit ended the search before it had a score
        }
        const int from = from_sq(m), to = to_sq(m);
        const Piece reveal = v.is_dark_move(m) ? deal[from] : NO_PIECE;
        const Piece capId = v.takes_dark(m) ? deal[to] : NO_PIECE;
        const Piece taken = capId ? capId : v.board[to];
        if (type_of(taken) == KING) { result = color_of(taken) == RED ? -1 : 1; break; }  // also the mover's own
        std::string err;
        if (!view[side].apply_observed(m, reveal, capId, &err) || !view[~side].apply_observed(m, reveal, NO_PIECE, &err)) {
            std::fprintf(stderr, "selfplay: apply failed: %s\n", err.c_str());
            recs.resize(first);
            return 0;
        }
    }
    for (std::size_t i = first; i < recs.size(); ++i)
        recs[i].result = int8_t(recs[i].stm == RED ? result : -result);
    return result;
}

}  // namespace

void selfplay(std::istringstream& is) {
    Config cfg;
    std::string key;
    while (is >> key) {
        if (key == "games") is >> cfg.games;
        else if (key == "nodes") is >> cfg.nodes;
        else if (key == "depth") is >> cfg.depth;
        else if (key == "threads") is >> cfg.threads;
        else if (key == "seed") is >> cfg.seed;
        else if (key == "random") is >> cfg.randomPlies;
        else if (key == "hash") is >> cfg.hashMb;
        else if (key == "maxply") is >> cfg.maxPly;
        else if (key == "out") is >> cfg.out;
        else if (key == "evalfile") {
            std::string path, err;
            is >> path;
            if (!nnue::load(path, &err)) {
                std::printf("info string selfplay: cannot load %s: %s\n", path.c_str(), err.c_str());
                return;
            }
            std::printf("info string selfplay: loaded %s\n", path.c_str());
        }
    }
    // The records are appended to a file that is there, if it holds records of this format.
    if (FILE* old = std::fopen(cfg.out.c_str(), "rb")) {
        RecordHeader h;
        const std::size_t got = std::fread(&h, 1, sizeof h, old);
        std::fclose(old);
        if (got && (got != sizeof h || std::memcmp(&h, &RECORD_HEADER, sizeof h) != 0)) {
            std::printf("info string selfplay: %s is not a file of these training records\n", cfg.out.c_str());
            return;
        }
    }
    // A run that was killed can leave part of a record at the end: what follows it would be read shifted.
    std::error_code ec;
    if (std::filesystem::is_regular_file(cfg.out, ec)) {
        const auto size = std::filesystem::file_size(cfg.out, ec);
        if (!ec && size % sizeof(TrainRecord)) std::filesystem::resize_file(cfg.out, size - size % sizeof(TrainRecord), ec);
        if (ec) {
            std::printf("info string selfplay: cannot repair the end of %s: %s\n", cfg.out.c_str(), ec.message().c_str());
            return;
        }
    }
    FILE* f = std::fopen(cfg.out.c_str(), "ab");
    if (!f) {
        std::printf("info string cannot open %s\n", cfg.out.c_str());
        return;
    }
    std::fseek(f, 0, SEEK_END);
    if (std::ftell(f) == 0) std::fwrite(&RECORD_HEADER, sizeof RECORD_HEADER, 1, f);
    Stats st;
    std::atomic<bool> failed{false};  // the file cannot be written (a full disk)
    std::atomic<int> next{0};
    std::mutex fileMutex;
    const auto t0 = std::chrono::steady_clock::now();
    auto work = [&] {
        Searcher a(1, std::size_t(cfg.hashMb)), b(1, std::size_t(cfg.hashMb));
        Searcher* S[2] = {&a, &b};
        std::vector<TrainRecord> recs;
        while (true) {
            const int g = next.fetch_add(1);
            if (g >= cfg.games || failed) break;
            recs.clear();
            const int r = play_one(cfg, mix(cfg.seed * 0x100000001B3ull + uint64_t(g)), S, recs);
            {
                std::lock_guard<std::mutex> lock(fileMutex);
                if (std::fwrite(recs.data(), sizeof(TrainRecord), recs.size(), f) != recs.size() || std::fflush(f)) failed = true;
            }
            st.records += recs.size();
            (r > 0 ? st.redWins : r < 0 ? st.blackWins : st.draws)++;
            const int done = ++st.games;
            if (done % 100 == 0 || done == cfg.games) {
                const double sec = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
                std::printf("info string selfplay games %d red %d black %d draw %d records %llu (%.0f rec/s) %.0fs\n", done,
                            st.redWins.load(), st.blackWins.load(), st.draws.load(),
                            (unsigned long long)st.records.load(), st.records.load() / std::max(sec, 1e-9), sec);
                std::fflush(stdout);
            }
        }
    };
    std::vector<std::thread> pool;
    for (int i = 0; i < cfg.threads; ++i) pool.emplace_back(work);
    for (auto& t : pool) t.join();
    if (std::fclose(f) || failed) {
        std::printf("info string selfplay: writing %s failed\n", cfg.out.c_str());
        std::fflush(stdout);
        return;
    }
    std::printf("info string selfplay done %d games, %llu records -> %s\n", st.games.load(),
                (unsigned long long)st.records.load(), cfg.out.c_str());
    std::fflush(stdout);
}

}  // namespace stonefish
