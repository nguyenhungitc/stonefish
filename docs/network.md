# Network and training

The network as built: the evaluator (`src/hnn`), the records and the self-play (`src/selfplay.cpp`, `train/recfile.py`), the trainer (`train/train.py`). The commands and the options are in the
[README](../README.md#training); one generation after another is made by the scripts of [`scripts/`](../scripts/README.md).

A network for standard jieqi does **not** fit: its king buckets need a king in the home palace, its pool belongs to one side, and it has never seen a hidden king.

## Inputs

Each perspective (the side to move, the opponent) sees the board from its own home rank:

| Part | Number | Notes |
|---|---|---|
| Piece × square | 16 kinds × 90 | Own and enemy `K R N B A C P` and face-down |
| Pool | 32 thresholds `urn[c][kind] >= j` | By colour, own first; one per colour for its hidden king |
| Palaces | 2 × 56, optional | `--palaces`, input scheme 1: nothing while the king is face down |
| Threats | 91,687, optional | `--threats WT`, see below |

- **No king buckets and no mirroring**: a king may be face down, and its palace anywhere.
- **Palaces are off by default**: over 12,000 games at 3,000 nodes per move, nets with these inputs did worse than nets without, by 8 Elo (95% interval −14 to −2).
- At most 64 features are active at once, not counting threats, which `f[64]` holds: at most 32 pieces, and each revealed piece has left the 32 thresholds, a revealed king for its palace.
- **A reveal** removes the threshold of the **colour of the revealed piece**, which may be the enemy's.
- **The number of face-down pieces** cannot be derived from the pool, which also holds pieces that were captured unseen. It follows from the face-down pieces on the board, which are features already.
- **The material scale** counts `urn · value`. The king's value there is 0.
- **The damping** towards a draw goes by the quiet moves, which a capture or a reveal starts again. The network is trained with it, so `Rule40Div` applies to the hand-written evaluation only.
- **The two own counters** of the 10-move limit are not inputs. The records hold them, so that this can be tried with the same data.

### Threat features

One input per attack: an attacker on one square, a victim of either side on another. Kings are neither, but they block and screen. Face-down pieces move as the piece of their start square; one on `e0` or `e9` is
only attacked. [`src/hnn/threats.h`](../src/hnn/threats.h) gives the exact definition, `train/threats.py` is the same for the trainer, and `stonefish_threattest` compares the incremental update with a full computation.

## What the network learns

It gives the value **after** a chance node; the search computes the probability of hitting a king. So it is trained on quiet positions; `keep_mask` in `train/records.py` drops:

- positions in check, and those whose best move captures, a face-down piece included;
- positions of a side at the 10-move limit: it may only reveal or capture, and the network does not see that;
- mate scores and won positions, such as those where the king can be taken.

## Training record

118 bytes, in a file with a header:

| Field | Type | Notes |
|---|---|---|
| `board` | `u8[90]` | |
| `stm` | `u8` | |
| `pool` | `i8[2][7]` | The pool by colour as seen by the side to move, the king last |
| `score` | `i16` | |
| `result` | `i8` | |
| `flags` | `u8` | 1 in check, 2 the move captures, 4 it reveals; the depth in bits 3 to 7 |
| `ply`, `move` | `u16`, `u16` | |
| `quiet` | `u8` | Plies since the last capture or reveal |
| `ownQuiet` | `u8[2]` | The own counters of Red and Black |
| `kingHome` | `i8[2]` | The squares where the kings were revealed, −1 while face down |

The header has the magic `STONEREC`, the format version 2 and **variant 2**, so that files of another variant are refused. Network files begin with `STONENN1` (raw), `STONENL1` or `STONENZ1` (compressed by
`stonefish_netpack`); the threat features follow the raw network after `STONETH1`.

## Self-play

- All 32 pieces are shuffled once onto the 32 start squares. Identities fixed from the start are equivalent to drawing at every reveal.
- Each side keeps its own view: it sees what it captures itself, on either side, and not the face-down pieces that the enemy captures.
- **Random opening moves** neither leave the king to be taken nor take a face-down piece, which may be a king, unless every move does. Otherwise openings decide games.
- A game ends when a king is captured, the mover's own included, and by the other rules of [`rules.md`](rules.md), section 8.
- Matches are played in pairs with the same deal and the sides swapped.

## Not built, and not measured

- **King buckets**: one bucket "king face down", plus 6 for (3 bands of ranks × centre or side files), mirrored when the king is on files `f`–`i`; no mirroring while it is face down.
- **Inputs for the counters**, which would also need more room than `f[64]`.
