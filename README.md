# Stonefish - *luck is a skill too*

Stonefish is a free UCI engine for **chaotic jieqi**. Jieqi (揭棋) is a xiangqi
variant in which the pieces start face down, shuffled, and are revealed when
they first move; in chaotic jieqi all 32 pieces of both sides, the kings among
them, are shuffled together: a piece belongs to the side of its colour once it
is revealed, whoever moved it, and a king's palace is where it was revealed. [AUTHORS](AUTHORS) names the projects it is
derived from.

[`docs/`](docs/README.md) has the full rules and the design of the engine. The
[network](#network) is published apart from the code, and the build embeds it.

It is written in C++20 and has:

* a board representation for face-down ("dark") pieces and for the **urn**, the
  pieces of both colours that they can still turn out to be;
* chance nodes in the search: a move of a face-down piece is evaluated over
  every identity it can turn out to be, and a capture of a face-down piece over
  the chances that it is a king, which wins or loses the game;
* an NNUE-style network (HNN) with features for face-down pieces and for the
  contents of the urn, evaluated with integer arithmetic so that every build
  gives the same values;
* an independent rules referee (`tools/native/`), which judges every game of a
  match and against which the engine's rules are tested.

Stonefish speaks UCI, with a FEN and move notation for face-down pieces (see
[UCI protocol](#uci-protocol)). It needs a GUI or another program that
knows the rules and tells the engine which piece was revealed after each
reveal; the repository has a [local board](#playing-against-it) in the
browser for that.

The repository also contains:

| Directory | |
| --- | --- |
| [`src/`](src/) | the engine; [`src/hnn/`](src/hnn/) the network evaluator |
| [`tools/`](tools/) | the rules referee ([`tools/native/`](tools/native/), C++, and [`tools/stonefish/`](tools/stonefish/), its Python side), refereed matches and SPRT, SPSA, the local board, training-record tools, the network packer ([`tools/hnn/`](tools/hnn/)), `check_all.sh` |
| [`train/`](train/) | the PyTorch trainer of the network |
| [`scripts/`](scripts/) | network fetch / publish, packaging of the release binary, and the training automation ([README](scripts/README.md)) |
| [`fishtest/`](fishtest/) | a single-machine fishtest to test patches with an SPRT or tune them with SPSA ([README](fishtest/README.md)) |
| [`tests/`](tests/) | the differential test against the referee, smoke tests and the test network (see [Testing your change](./CONTRIBUTING.md#testing-your-change)) |
| [`.github/`](.github/) | CI, binaries, releases and the fishtest image (GitHub Actions) |

## Network

The engine evaluates with an HNN network: a raw `.hnn` file (magic
`STONENN1`) or a compressed `.nnue` (`STONENL1`, `STONENZ1`), recognised by its
first bytes whatever the file name. A network may have threat features (a
`STONETH1` trailer, see [Network](#network-srchnn) below), which make the file
much larger: 91,687 × Wt bytes more, 11.7 MB for Wt = 128. `stonefish_netpack z`
(`STONENZ1`) packs such a network smallest but takes about 1.5 s to decode it
at every load; `stonefish_netpack leb` (`STONENL1`) keeps the trailer as it is and
decodes in about 0.1 s.

The official network, `stonefish.nnue`, is published as the single file of the
hidden git ref `refs/assets/net` of this repository (by
`scripts/push_net.sh`), apart from the history of the code.
`scripts/net.sh` fetches it to `nets/stonefish.nnue` (a local copy, ignored by
git; a network of another engine does not fit this one), where the checks, the tools, fishtest, the build (which
embeds it) and the release archive take it:

```sh
sh scripts/net.sh                       # nets/stonefish.nnue from refs/assets/net
sh scripts/push_net.sh path/to/net      # publish another network as refs/assets/net
build/stonefish_netpack z best.hnn best.nnue    # a trained .hnn packed into the compressed form
build/stonefish_netpack leb best.hnn best.nnue  # the same for a net with threat features (fast to decode)
```

The engine loads its network in this order:

1. The file `EvalFile` names: by default `stonefish.nnue` in the current
   directory, or else in the engine's own directory (where the release archive
   puts it); a relative path is looked for the same way.
2. The network embedded in the binary (CMake `STONEFISH_EMBED_NET`, below; the
   published binaries embed the published network), when `EvalFile` is empty,
   is the default name and no such file exists, or names a file that cannot be
   loaded. In the last case the engine first prints `info string EvalFile load
   failed: <path>: <reason>`, so that a mistyped path does not pass unseen;
   `tools/match.py` voids a game whose engine printed it.
3. Without either, `info string ERROR: no network: <reason>`, and the engine
   plays with a much weaker hand-written evaluation.

The network of the default `EvalFile` is loaded at the first command that
needs a network (`isready`, `go`, `eval`, `bench`, ...), not at startup, so a
GUI or a match tool that sets `EvalFile` first does not decode the default one
for nothing. The first `isready` says which network was loaded (`EvalFile
loaded <path> (...)` or `embedded network stonefish.nnue loaded (...)`, with the
md5 of the decoded network), and so does every `setoption name EvalFile`. `compiler` says
whether a network is embedded and its size. The `selfplay` command's `evalfile`
does not fall back: a file it cannot load is an error.

## Rules implemented

The rules are those of [`docs/rules.md`](docs/rules.md); in short:

* Board and starting points as in xiangqi, red moves first. All 32 pieces of
  both colours are shuffled together, face down, on the 16 starting points of
  each side.
* A face-down piece moves and captures like the piece whose starting point it
  stands on, for the side whose half it stands on, and is revealed at its
  destination, where it belongs to the side of its colour. A face-down
  advisor's move stays in the palace, a face-down elephant's on its own half;
  a face-down piece on e0 or e9 moves one step in the palace, like a king, but
  does not capture along an open file.
* Revealed advisors move one diagonal step anywhere, revealed elephants two
  diagonal steps (eye empty) anywhere, both crossing the river. A soldier
  moves forward on its own half (even when revealed on its back rank) and also
  sideways beyond the river, never backward.
* A king moves one step in its palace, the 3 × 3 points around the point where
  it was revealed, moved inwards at the edge of the board. The palace does not
  move with it.
* A side may capture its own face-down pieces.
* A king is captured face down like any piece: the side that takes the enemy's
  wins, the side that takes its own loses. A face-down king is never in check.
* The game is won by capturing the king, also with the other king along an open
  file or rank, when both are face up. Moves that leave the king to be taken are legal; checkmate does not end
  the game. A side without any move loses.
* A side with face-down pieces that has made 10 moves in a row without a reveal
  or a capture must reveal or capture, unless its king is face up and none of
  these moves is safe for it.
* The third occurrence of a position ends the game: a side that made a new
  threat to the king with every move, or else one that chased a piece with every
  move, loses; otherwise the side that just moved loses if it still has
  face-down pieces, and else the game is drawn.
* 80 plies without a reveal or a capture draw.
* Reveals are public; a face-down piece that is captured is shown only to the
  side that captured it.

The referee ([`tools/native/stonefish/`](tools/native/stonefish/)) implements these
rules independently; `stonefish_difftest` compares the engine's moves, safety,
checks, chase threats, counters and results with it.

## UCI protocol

The engine speaks UCI with the following additions.

### FEN

A FEN has nine fields, `board side urn quiet-plies move-number red-counter
black-counter red-king-point black-king-point`, all of them required:

```
xxxxxxxxx/9/1x5x1/x1x1x1x1x/9/9/X1X1X1X1X/1X5X1/9/XXXXXXXXX w R2A2C2P5N2B2K1r2a2c2p5n2b2k1 0 1 0 0 - -
```

* Board: from rank 9 to rank 0, the xiangqi letters `K R N B A C P`
  (uppercase for Red, the side moving first, lowercase for Black), plus
  `X` / `x` for a face-down piece, which is accepted only on a starting point
  of its own side.
* Side to move: `w` (or `r`) for Red, `b` for Black.
* **Urn**: how many pieces of each kind and colour the face-down pieces can still
  be, as `<letter><count>` pairs, e.g. `R2A2C2P5N2B2K1r2a2c2p5n2b2k1` at the start.
  The engine writes them in the order `R A C P N B K` and reads them in any
  order; kinds that are not listed count as 0, and `-` means an empty urn. The
  urn also holds the face-down pieces that were captured without the engine's
  side seeing them, so it must hold at least as many pieces as there are
  face-down pieces on the board.
* Plies since the last reveal or capture (0 to 80), then the move number (from
  1).
* The moves in a row that Red, then Black, has made without a reveal or a
  capture (0 to 10; 0 for a side without face-down pieces).
* The points where the red, then the black king was revealed, which fix their
  palaces; `-` for a king that is still face down.

`position startpos` uses the FEN above. A FEN that cannot be read (a missing
field, a bad character, a rank without 9 files, a face-down piece off its
starting point, a second king, a king that is neither on the board nor in the
urn, a king out of its palace, more hidden kings than face-down pieces, more
pieces of a kind on the board and in the urn than at the start, an urn smaller
than the number of face-down pieces, a counter out of its range) is refused with
`info string bad fen: ...`, and the engine
keeps its previous position. `tests/invalid_input.py` checks these refusals
and that no input crashes the engine.

### Moves

Moves use coordinate notation (`h2e2`): files `a`–`i`, ranks `0`–`9` from
Red's side. Moves sent to the engine carry extra letters for what the side
that sends them saw:

| Situation | Format | Example |
|---|---|---|
| Move of a revealed piece or a king | `<from><to>` | `h2e2` |
| A face-down piece moves: the revealed piece is **required**, in the case of its own colour | `<from><to><piece>` | `a3a4P`, `a3a4r` |
| A face-down piece is captured by a revealed one and the engine's side saw it | `<from><to><captured>` | `b9d9a` |
| Both | `<from><to><piece><captured>` | `b2b9Pr` |

The letters are read by their position, never by their case: the first one is the
revealed piece whenever the mover was face down.
In `b2b9Pr`, a face-down piece on Red's cannon point captures on b9, turns out
to be a soldier, and the piece it took was a chariot. Only the capturer's
record of the move names the captured piece; the other side's record leaves it
out. An `x` or `X` in the suffix, which some programs write after a lone reveal,
is ignored. The revealed or captured identity must still be in
the corresponding urn, and may not leave a hidden king without a face-down
piece to be. A captured `K` or `k` ends the game: no move can follow it.

If a move is illegal or its letters are invalid, the engine prints
`info string bad move <move>: ...` and ignores that move and the ones after
it; the position is the one before the bad move. After a `position` command
that was refused (a bad fen, a bad move), `go` does not search: the engine
answers `info string no search: ...` and `bestmove (none)` until a `position`
command is accepted.

```
position startpos moves a3a4P
position startpos moves b2b9Pr a9b9r
```

### Engine output

* `bestmove` is always a plain coordinate move. When it moves a face-down
  piece, the GUI reveals the piece and sends its identity back in the next
  `position` command.
* A PV in `info` lines stops after the first move of a face-down piece,
  because the continuation depends on the piece that will be revealed.
* With `Ponder` on, `bestmove` also names the second move of the PV as the
  move to ponder on, when there is one (there is none after a face-down move).
* Scores of moves of face-down pieces are expected values over the possible
  identities (`score cp`, or `score mate N`). With no move at all,
  or after its king was taken, the engine answers `info depth 0 score mate 0` and
  `bestmove (none)`.
* `mate N` counts the moves up to the capture of the king: `mate 1` takes it now,
  and a side that is checkmated is at `mate -1`. It still gets a `bestmove`: the
  game goes on.

`go` takes `wtime btime winc binc movestogo`, `movetime`, `depth`, `nodes`,
`infinite`, `ponder`, `mate N` and `searchmoves`. A `go ponder` search has no
time limit until `ponderhit`, from which its clock runs; a pondering or
infinite search answers only after `ponderhit` or `stop`. With `Ponder` off,
`go ponder` is searched as a plain `go`, which answers on its own clock.
`go mate N` stops at
a mate in N moves or fewer. A word after `searchmoves` that is not a legal
move is left out (`info string searchmoves: <word> is not a legal move, left
out`); when none of them is legal the engine does not search and answers
`info string no search: no legal move in searchmoves` and `bestmove (none)`.

### UCI options

| Option | Default | Meaning |
| --- | --- | --- |
| `Hash` | `64` | Transposition table size in MB (1 to 16384) |
| `Threads` | `1` | Search threads (Lazy SMP, 1 to 256) |
| `EvalFile` | `stonefish.nnue` | The network file; `<empty>` (or a file that cannot be loaded) for the embedded network (see [Network](#network)) |
| `Clear Hash` | | Clears the transposition table and the search histories |
| `MultiPV` | `1` | Number of lines searched and reported |
| `Ponder` | `false` | `bestmove` names a move to ponder on; off, `go ponder` is a plain `go` |
| `HNNScale` | `1000` | Scale of the network's value in permille (100 to 4000) |
| `NodesTime` | `0` | For tests on a loaded host: the clock runs on nodes, N per millisecond (0: wall clock) |

Every search parameter is also a spin option (`ChanceK`, `ChanceMix`,
`LmrDiv`, `RfpMargin`, `ChaseRule`, ...): the plain ints of the `params()`
table in [`src/search.cpp`](src/search.cpp), with the measured configuration as
their defaults; `uci` lists them all with their ranges. SPSA
(`tools/spsa.py`, fishtest) tunes through them. An option the engine does not
have is answered with `info string unknown option <name>`. Option names are
matched without regard to case (`setoption name hash value 32`). A spin value out of
its range is clamped to it; one that is not a number is refused with `info
string bad value <value> for option <name>`.

### Debugging commands

* `d` prints the board (`X` / `x` for face-down pieces) and the FEN.
* `moves` lists the legal moves; `see MOVE` prints the static exchange value of
  a move.
* `eval` prints the hand-written evaluation (`classical`) and the evaluation
  in use (`eval`, the network's when one is loaded).
* `perft N` counts move paths with every face-down piece as the piece of its
  start square (50, 2,488 and 119,536 from the start for N = 1 to 3); `perftc N` expands the chance outcomes and prints
  the leaves and the expected mass.
* `bench [DEPTH]` (default 7) searches a fixed set of positions and prints the
  node count, the signature of the build (166,769 with the test network, 179,511
  with the test network with threat features, see
  [Contributing](#contributing)); `nnbench` times the network's evaluate,
  update and refresh.
* `compiler` prints the compiler and the instruction set of the build (see
  [Universal binary](#universal-binary)).
* `selfplay` plays games and writes training records (see
  [Training](#training)).

Arguments on the command line run one command and exit, as in
`build/stonefish perft 3`.

## Compiling

With CMake 3.20 or later and a C++20 compiler:

```sh
cmake -S . -B build
cmake --build build -j4
```

This builds the engine (`build/stonefish`), the tests of the rules
(`build/stonefish_difftest`) and of the search (`build/stonefish_searchtest`), and the referee's library
(`build/lib/libstonefish_rules.so`), which `tools/match.py` and `tools/play.py`
load from there (or from `$STONEFISH_NATIVE_LIBRARY`); the target `stonefish_netpack`
(`--target stonefish_netpack`) builds the network packer.

| CMake option | Default | |
| --- | --- | --- |
| `CMAKE_BUILD_TYPE` | `Release` | `-O3` |
| `STONEFISH_NATIVE` | `ON` | `-march=native`; `OFF` gives a portable build (the same evaluations, slower) |
| `STONEFISH_SANITIZE` | `OFF` | AddressSanitizer and UndefinedBehaviorSanitizer |
| `STONEFISH_LTO` | `OFF` | link-time optimisation (it measured no faster here) |
| `STONEFISH_PEXT` | `OFF` | gathers a file's occupancy on the bitboards with PEXT instead of a multiply (the same search; for CPUs where PEXT is fast) |
| `STONEFISH_UNIVERSAL` | `OFF` | a universal binary (below; Linux x86-64 and arm64) |
| `STONEFISH_EMBED_NET` | `ON` | embed the network `STONEFISH_NET_FILE` in the binary, if that file exists |
| `STONEFISH_NET_FILE` | `nets/stonefish.nnue` | the network to embed (`sh scripts/net.sh` fetches the published one there) |

The network to embed is looked for when CMake configures: fetch it with
`sh scripts/net.sh` first (or run `cmake` again after), otherwise CMake warns
and the binary embeds none. A file that is not a network is an error. The
embedded network is used when `EvalFile` gives none (see [Network](#network));
`tests/evalfile_smoke.py BIN [--net NET]` checks the order, and with `--net`
that the embedded network is `NET`.

### Universal binary

```sh
cmake -S . -B build -DSTONEFISH_UNIVERSAL=ON
cmake --build build -j4 --target stonefish
```

builds one binary that runs on every Linux x86-64 or arm64 CPU at the speed of
the matching build. It is the engine built for the baseline of the
architecture, with the engine built for every higher instruction set embedded
in it; at startup it runs the highest build the CPU supports (from memory,
`memfd_create` and `fexecve`, in the same process):

| Architecture | Builds (lowest first) |
| --- | --- |
| x86-64 | `x86-64` (SSE2), `x86-64-v2` (SSSE3, SSE4.1, POPCNT), `x86-64-v3` (AVX2, BMI2), `x86-64-avxvnni` (AVX-VNNI), `x86-64-v4` (AVX-512 BW), `x86-64-avx512icl` (AVX-512 with VNNI and VBMI2) |
| arm64 | `armv8` (NEON), `armv8-dotprod` (dot product instructions) |

* Every build gives the same evaluations and the same bench signature (the
  network's arithmetic is integer). `tests/universal_smoke.py BIN` checks every
  build the CPU runs: perft, the bench signatures, the network evaluator, the
  embedded network, and that the network next to the binary is found.
* The network is embedded once, in the binary, which hands it to the build it
  starts through an inherited memfd (`STONEFISH_UNIVERSAL_NET_FD`).
* The builds the CPU lacks can be checked under Intel SDE (`sde64 -adl --
  BIN` runs the `x86-64-avxvnni` build, `-icx` the `x86-64-avx512icl` one,
  ...): the binary starts its build through `/proc/self/fd`, which SDE
  follows.
* `compiler` prints the build that runs. `STONEFISH_UNIVERSAL_ARCH=list` in the
  environment lists the builds and the one this CPU gets;
  `STONEFISH_UNIVERSAL_ARCH=<build>` forces one (the CPU must support it), e.g.
  to compare them on one machine.
* When a build cannot be started from memory (a kernel or a sandbox that
  forbids it), the binary says so on stderr and runs its baseline build.
* Every build is compiled separately (`build/universal/`), so the build takes
  about as many times longer as there are builds. It does not go with
  `STONEFISH_SANITIZE` or a `-march` in `CMAKE_CXX_FLAGS`;
  `-DCMAKE_EXE_LINKER_FLAGS="-static-libstdc++ -static-libgcc"` links the C++
  runtime statically, as the published binaries do.

The release archives (`scripts/package_binary.sh`, made by the GitHub
workflows from `pro`), `stonefish-ubuntu-x86-64-universal.tar` and
`stonefish-ubuntu-arm64-universal.tar`, hold the universal binary (with the
published network embedded), the same network as `stonefish.nnue`, this README,
AUTHORS and the licence.

## Search and evaluation

### Information model

The urn holds the pieces of both colours still unaccounted for, as seen by the
side the engine plays for: also the face-down pieces captured without its
seeing them. As the game is still on, a king that is not face up is under one of
the D face-down pieces on the board, each with probability 1 / D. A face-down
piece is therefore a given hidden king with probability `1 / D` and a piece p
of another kind with `(D − K) / D · urn[p] / (urnTotal − K)`, for K hidden kings.
In search, moving a face-down piece is a chance node with up to fourteen
outcomes. Capturing one first is a chance node that wins with `1 / D` when the
enemy's king is hidden and loses with `1 / D` when the own one is; else the game
goes on with the urn unchanged and D − 1 face-down pieces.

### Search ([`src/search.cpp`](src/search.cpp))

* PVS with a transposition table, null move, reverse futility, futility and
  late-move pruning, LMR, SEE pruning, killers, counter-moves, butterfly,
  continuation and capture history, check extension, aspiration windows and
  Lazy SMP.
* Chance nodes average their outcomes in expected-score space,
  `sigmoid(v / ChanceK)`, with values saturating at ±10000.
  * At an expanded chance node (`ChanceMix 6`, the default) every identity gets
    an open-window search at depth − 6 and the most numerous identity a
    full-depth search; the value is the probability-weighted average with the
    full-depth value in place of that identity's shallow one (whose own
    shallow search is therefore skipped). At an open-window (PV) node the
    shallow searches go to depth − 3 instead. `ChanceMix 0` searches every
    outcome at full depth with the parent's window instead.
  * `ChanceXDepth 1` (the default): every chance node of the main search with
    depth 1 or more is expanded this way, however many chance nodes lie above
    it on the line. Elsewhere (in quiescence, and at depth 0 once the line has
    used its expanded chance layers, `MaxChanceLayers`) the move plays one
    representative identity, the one whose value is closest to the urn's mean,
    never a king.
* What the capture of a face-down piece gains or loses by the kings counts in
  the move ordering, in quiescence and in the SEE pruning.
* The options that failed their tests have been removed together with
  their code.
* The rules in search are those of the referee: no legal move loses; at a
  repetition the side responsible for a perpetual check or, with
  `ChaseRule 1` (the default), a perpetual chase loses (a port of the
  referee's chase classification); otherwise the side that just moved loses
  if it still has face-down pieces, else the repetition is a draw. The 80-ply
  rule draws.

### Network ([`src/hnn/`](src/hnn/))

* Inputs per perspective: 16
  piece kinds (own and opponent's `K R N B A C P` and face-down) on 90 points,
  oriented to the perspective's home rank, and 32 urn thresholds
  `urn[c][t] >= j`, the hidden kings among them. A network trained with
  `--palaces` has 2 × 56 more inputs: where the palace of each revealed king
  is, which the king's square no longer tells once it has moved. There are no
  king buckets: a king may be face down, and its palace anywhere.
* Threat features (optional, [`src/hnn/threats.h`](src/hnn/threats.h)): one
  input per attack in the position, an attacker (any piece but a king) on
  one point that attacks a piece (but a king) of either side on another, by
  the engine's movement rules (face-down pieces move as the piece of their
  start point, with the face-down limits; one on e0 or e9 is only attacked;
  kings block and screen), oriented like the other inputs: 91,687 inputs, of which a position has
  a few dozen. Each adds an int8 row into the first Wt accumulator lanes; a
  move changes a handful of them, generated from the bitboards before it.
* Layers: inputs → W int16 accumulators and 16
  PSQT columns, the same weights for both perspectives, updated incrementally;
  the pairwise product of each half → W bytes; one of 16 layer stacks (by the
  number of pieces and whether any is face down): W → 16 → [square, clipped]
  30 → 32 → 1, with a skip from the 16th L1 output and the PSQT column of the
  stack. A version-3 file has another head (L1 16 or 32, L2 32 or 64, an
  optional squared L2).
* The value is scaled by material and damped by the count of quiet moves inside
  the evaluator (the search's own `Rule40Div` shrink applies to the
  hand-written evaluation only). Kernels for AVX-512, AVX2, SSE and NEON;
  integer arithmetic (and the engine is compiled with `-ffp-contract=off`), so
  every build and CPU gives the same values.

## Training

`train/train.py` (PyTorch, `train/requirements.txt`; CUDA, or `--device cpu`)
trains on TrainRecords, the records of the engine's `selfplay` command
(`src/selfplay.cpp`; `train/recfile.py` describes the file), and writes `best.hnn` and
`last.hnn` with their `.pt` states. `--init` takes a net file, such as the
published `stonefish.nnue`, and continues from its weights exactly (with its
width, head and threat features), so the next network starts
from the current one:

```sh
printf 'selfplay evalfile nets/stonefish.nnue games 20000 nodes 5000 threads 8 out data/gen0.bin\nquit\n' | build/stonefish
printf 'selfplay evalfile nets/stonefish.nnue games 500 nodes 5000 threads 8 seed 7 out data/val0.bin\nquit\n' | build/stonefish
python3 train/train.py data/gen0.bin --val-file data/val0.bin --init nets/stonefish.nnue \
    --wt 0 --ws 0.7 --wr 0.3 --epochs 3 --out runs/gen1
```

* The first network is made without `--init`, from games that the hand-written
  evaluation plays (`selfplay` without `evalfile`, in a build with
  `-DSTONEFISH_EMBED_NET=OFF`).
* A record file starts with a header that names the variant and the version of
  the format; files of another kind, or without the header, are
  refused. `tests/record_test.py` replays the records with the referee.
* The trainer leaves out positions in check, captures, mate scores and
  positions at the 10-move limit. The records hold the two own counters, which
  the network does not see yet.
* `selfplay` takes `games` (default 100), `nodes` (5000) or `depth`, `threads`
  (1), `seed` (1), `random` (random opening plies, 6), `hash` (MB, 16),
  `maxply` (600), `out` (`selfplay.bin`) and `evalfile`.
* Training target, in win-probability space: `wt · sigmoid(teacher / K) +
  ws · sigmoid(score / K) + wr · (result + 1) / 2`, with `K` fitted on the data
  (`--k` fixes it). The teacher (`--teacher`) is an HNN net with the standard
  head, with or without threat features, evaluated exactly as the engine does
  (`train/hnn_ref.py`); `--wt 0` trains without one. Quantisation-aware in the last quarter of the steps
  (`--qat-from`).
* A new network from scratch: `--width`, `--l1`/`--l2`/`--sq2`. `--threats WT` gives a network threat
  features of WT lanes (a multiple of 32 up to the width), a new one or one of
  `--init` that has none, as zero rows: it starts as it was. The features are
  computed on the device (`train/threats.py`, the same as the engine's).
  `train/hnn_file.py` reads and writes net files as weights (numpy only).

A new network must then win an SPRT against the current one
(`tools/match.py`). `scripts/pipeline.sh` does all of this for one generation
and `scripts/autotune.sh` repeats it until the Elo stops rising
([scripts/README.md](scripts/README.md)).

## Playing against it

```sh
python3 tools/play.py            # then open http://localhost:8765
```

A local board in the browser (`tools/play.py` and `tools/play.html`, Python
standard library only). The server listens on 127.0.0.1 and talks to one
local engine process; it connects to nothing else. Options: `--port`,
`--engine` (default `build/stonefish`, or the newest `bin/stonefish-v*` if there
is one), `--net`, and `--threads` and `--hash` as defaults for the new-game
dialog.

* New game: your colour, a game clock (minutes and seconds per move) or a
  fixed time per engine move, threads, hash, and whether the engine thinks on
  your time.
* The referee is the rules library of `tools/native/`, the deal is random, and
  the browser is told only what a player at the board sees: reveals are
  public, a face-down piece you capture is shown to you alone, and a face-down
  piece the engine captures from you stays unknown to you until the game is
  over. The engine receives its own observation, exactly as in `match.py`.
* Finished games are appended to `runs/play/games.jsonl` (seed, moves,
  result).

## Tools

* `tools/match.py`: refereed matches on seeded deals in colour-swapped pairs;
  each engine receives only its own observation, as move tokens of the
  notation above. It reports Elo with trinomial and pentanomial intervals. Engines are
  given as `--engine name=path[:Opt=val,...]`; `random` as the path is a player
  of random moves. `--sprt E0 E1` stops at a generalized SPRT decision
  on the pairs (`--sprt-model logistic`, the default, or `normalized` for nElo
  bounds, `--sprt-alpha` for its risk). A crash or a missing answer loses the
  game (`failures` in `summary.json`). `--resume` continues a stopped match, if
  the engines, networks and settings are the same; `--scores` records the engines' scores for training.
* `tools/sprt.py GAMES --engine NAME --elo0 E0 --elo1 E1`: the pentanomial
  GSPRT (exact maximum likelihood, logistic or normalized Elo)
  with Elo, nElo and LOS, for the `games.jsonl` of any run, finished or not.
* `tools/spsa.py`: SPSA tuning of search parameters and of the weights of the
  hand-written evaluation (options `Ev...`) on game pairs.
* `tools/games2rec.py`: training records from refereed games (`match.py
  --scores`); `tools/label.py`: re-labelling of records with another engine's
  scores; `scripts/datatool.py`: record files (count, score scale, rescale,
  cat, stats).
* `scripts/pipeline.sh`, `scripts/autotune.sh`: the training automation
  ([scripts/README.md](scripts/README.md)).
* `fishtest/`: a local fishtest that builds branches and plays SPRT and SPSA
  tests through `tools/match.py` ([fishtest/README.md](fishtest/README.md)).

## Contributing

See the [Contributing Guide](./CONTRIBUTING.md). Changes to the search or
evaluation should be validated by testing against the current version of
Stonefish, e.g. with the local [fishtest](fishtest/README.md) or
`tools/match.py`; any claim about the engine's strength must give the match
command and its records.

`bash tools/check_all.sh` checks a clean clone: the engine's rules against the
referee (`stonefish_difftest`), perft, the `bench` signatures (166,769 nodes with
the test network of `tests/testnet.py`, 179,511 with its threat features), the
odds and mates of the search (`stonefish_searchtest`), the network evaluator, the
threat features (`stonefish_threattest`), pondering, the referee's library, the
local board and the trainer. A change that is meant to
keep the search as it is must keep the bench signatures.

## Terms of use

Stonefish is free and distributed under the
[**GNU General Public License version 3**](./Copying.txt) (GPL v3), or any
later version. Its authors, and the authors and licences of the projects it
contains code from, are in [AUTHORS](AUTHORS). To cite it, see [CITATION.cff](CITATION.cff).

Essentially, this means you are free to do almost exactly what you want with
the program, including distributing it among your friends, making it
available for download from your website, selling it (either by itself or as
part of some bigger software package), or using it as the starting point for
a software project of your own.

The only real limitation is that whenever you distribute Stonefish in some way,
you MUST always include the license and the full source code (or a pointer to
where the source code can be found) to generate the exact binary you are
distributing. If you make any changes to the source code, these changes must
also be made available under GPL v3.
