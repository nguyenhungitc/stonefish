# The engine

How the engine deals with what is particular to chaotic jieqi. The rules are in [`rules.md`](rules.md); the search, the network and the training are described in the
[README](../README.md).

## 1. Position

- **One pool for both sides**: `urn[c][slot]` counts the pieces of **colour c** still in the pool, not the pieces of side c. It has seven slots, the king last.
- A revealed piece goes to the side of its colour, which may be the opponent of the mover. A side can own up to 32 pieces, or none.
- **`kingSq[c]` = −1** while the king of colour `c` is face down: "no king in sight" is a normal state. **`kingHome[c]`** is the square where it was revealed, −1 while face down; set once,
  never changed. The two differ: the king walks around inside a fixed palace.
- **The palace** follows from `kingHome`: `left = clamp(file − 1, 0, 6)`, `bottom = clamp(rank − 1, 0, 7)`, 3 × 3 squares, 56 palaces in all.
- A face-down piece moves by its role, the piece of its start square; on `e0` and `e9` that is one step inside the home palace, without the capture of facing kings.
- **Counters**: `quiet` goes to 0 on a capture or a reveal; `ownQuiet[c]` is the counter of the 10-move limit, 0 for a side without face-down pieces, also when the enemy captured its last one.
- **Keys**: a repetition compares the board, the side to move, the pool and the palaces, not the counters. The transposition table adds the two own counters (`tt_key`), because the same
  board is worth different things with a counter of 9 and of 0.

## 2. Moves and kings

Four notions of a move or a check are kept apart:

| Notion | In `Position` | Used for |
|---|---|---|
| Follows the piece's movement | `gen_moves`, `has_move` | The `stalemate` ending |
| Accepted by the rules | `gen_legal` | The 10-move limit |
| Safe: the own king cannot be taken after it, before the reveal | `safe` | The exemption from the 10-move limit, pruning |
| In check; a **new** threat to the king | `checkHist`; `threatHist` | Extensions and evasions; perpetual check |

- Targets are empty squares, all enemy pieces **including the king**, and **all face-down pieces**, own ones too. Only own face-up pieces block.
- A face-down king is **never in check**; all moves of that side are safe and it has no pinned pieces.
- **Kings face along files and ranks**, but only two revealed kings. A king may capture the other even outside its palace. For adjacent kings the capture is generated only **once**: it is both a
  step and a facing capture.
- **The 10-move limit**: with the counter at 10 and a safe capture or reveal available, only captures and reveals are generated, unsafe ones too. A side with a face-down king can be forced to
  capture a face-down piece even though it may hit its own king.
- A side without pieces on the board (its king still under one of the enemy's face-down pieces) loses, `stalemate`.
- **Perft** counts with every face-down piece as the piece of its start square: **50 / 2,488 / 119,536** from the start. Taking a king ends a path and the counters are ignored.

## 3. Capturing face-down pieces: probabilities

That the game is still on means that no face-down piece captured so far was a king. Everyone knows that, even without having seen the captured pieces. Let:

- `D`: number of face-down pieces on the board;
- `N`: pool total from one's own point of view, `N ≥ D`;
- `K`: number of kings still face down (0, 1 or 2).

The face-down kings are certainly on the board, so for any face-down piece:

```
P(it is the Red king) = P(it is the Black king) = 1 / D          (if that king is still face down)
P(it is of kind t, not a king) = (D − K) / D · n_t / (N − K)
```

With `N = D` (the referee's view, or everything seen) this reduces to `n_t / N`. When the enemy has captured face-down pieces that one has not seen, using `1/N` **underestimates** the chance of hitting a
king.

### The capture node

```
p⁺ = (enemy king face down) ? 1/D : 0          instant win
p⁻ = (own king face down) ? 1/D : 0            instant loss
E  = p⁺ · 1 + p⁻ · 0 + (1 − p⁺ − p⁻) · E[next position, knowing the captured piece is not a king]
```

- The "game goes on" outcome does not branch on the identity: keep the pool and lower `D` by 1. The chance that a remaining face-down piece is a king then rises by the formula above.
- **Face-down takes face-down**: look at the captured piece first (the two final outcomes), then branch on the revealed piece with `D − 1`. The order of the draws does not affect the result. Revealing a king
  does not change the outcome.
- Average on the **win probability scale** (`v2e`/`e2v`), where an instant win is 1 and an instant loss is 0. Averaging centipawns would be badly wrong, because mate scores are 32,000.
- The combined value is not a mate unless every outcome wins. With one face-down piece left and one king face down, `D = 1`: capturing it wins or loses for certain.
- With both kings face down, `p⁺ = p⁻`: the two cancel out in an equal position; the side that is **behind** gains by capturing face-down pieces, the side that is ahead loses by it. This is why it has to be
  computed on the probability scale.
- Two lopsided cases: with the own king revealed and the enemy king face down, capturing face-down pieces has only upside; the other way round, each capture carries a `1/D` chance of losing at once.

### In the search

- Capturing a face-down piece is not an ordinary capture while a king is hidden: the gain of the final outcomes, computed on the probability scale, is added to its material value in the move
  ordering, in quiescence and in the SEE pruning.
- **An unsafe move is not lost at once** if it captures a face-down piece that may be the enemy king: only its "game goes on" outcome is `mated_in(ply + 2)`.
- The representative identity of a chance node that is not expanded is never a king.
- A captured face-down piece whose identity is unknown stays in the pool: each remaining face-down piece is still distributed uniformly over the pool, apart from the kings as above.
- A node whose side to move can take the revealed king is worth `mate_in(ply + 1)`. `mate` scores count up to the **move that captures the king**.
- Without a safe move, `bestmove` is still a legal move: the opponent may miss the capture.
- A side bound by the 10-move limit cannot stand pat in quiescence, and a side whose counter is 9 or 10 makes no null move: having to capture or reveal can hurt.

## 4. Repetition and chase

- Inside the tree the first repetition decides: the loop from the last occurrence is judged as if this were the third one. The verdict on a real third occurrence uses the loop from the second.
- In this order: exactly one side made a new threat to the king with every move, and it loses; no such threat in the loop and exactly one side chases, and it loses; otherwise the side that just moved
  loses if it has face-down pieces, else it is a draw.
- Perpetual check counts only against a revealed king.
- A face-down piece on the king square (`G` in [`rules_reference.py`](rules_reference.py)) neither chases nor is chased, but it **does protect** pieces in the home palace. A revealed king protects
  pieces in its own palace. Pins caused by facing kings count along ranks too. A king that is face down is not exposed.
- A FEN from the last capture or reveal, plus the quiet moves after it, is enough history. From a FEN without moves the engine cannot know about earlier occurrences.

## 5. FEN and UCI

```
<board> <w|b> <pool> <quiet moves> <move number> <Red counter> <Black counter> <Red king's reveal square> <Black king's reveal square>
xxxxxxxxx/9/1x5x1/x1x1x1x1x/9/9/X1X1X1X1X/1X5X1/9/XXXXXXXXX w R2A2C2P5N2B2K1r2a2c2p5n2b2k1 0 1 0 0 - -
```

- A king is on the board **if and only if** it has a reveal square and is no longer in the pool, and it is inside the palace given by that square. The pool total is at least the number of face-down
  pieces, and these at least the number of hidden kings. Positions with facing kings, or whose last mover left its king open, are accepted.
- The letters of a move are read by **position**, not by case:

| Mover | Target | Letters | Meaning |
|---|---|---|---|
| face down | empty or face up | 1 | revealed piece |
| face down | face down | 2 | revealed piece, captured piece |
| face down | face down | 1 | revealed piece; captured piece not seen |
| face up | face down | 1 | captured piece |
| face up | face down | 0 | captured piece not seen |

- A captured king letter means that the game is over, so no move can follow it.
- `bestmove` has 4 characters, without letters.

## 6. Network

As built (`src/hnn`, `train`):

- **No king buckets and no mirroring**: a king may be face down, and its palace anywhere.
- **The hidden kings are pool thresholds**: 32 thresholds in all.
- **Palaces** (optional, input scheme 1 of the file, `train.py --palaces`): each side's palace, one of 56, nothing while its king is face down.
  Off by default: over 12,000 games at 3,000 nodes per move, nets with these inputs did worse than nets without, by 8 Elo (95% interval −14 to −2).
- No more than 64 features are active at once, which `f[64]` holds: at most 32 pieces, and each revealed piece has left the 32 thresholds, a revealed king for its palace.
- `D` cannot be derived from the pool when `N > D`, but it follows from the face-down pieces on the board, which are already features.
- The network learns the value **after** the chance node; the search computes the probability of hitting a king. Records whose best move captures a face-down piece are dropped like those of other captures.
- The `TrainRecord` holds the kings in the pool, their reveal squares and the two counters.

Not built, and not measured:

- **King buckets**: one bucket "king face down", plus 6 buckets for (3 bands of ranks × centre or side files), mirrored when the king is on files `f`–`i`; no mirroring while it is face down.
- **Inputs for the counters**, which would also need more room.
