# Documentation of Stonefish

In chaotic jieqi all 32 pieces, the kings among them, are shuffled face down into one pool. A revealed piece belongs to the side of its colour, a king's palace is wherever it is revealed, and
capturing a face-down piece can hit the enemy king (an instant win) or one's own (an instant loss).

| File | Contents |
|---|---|
| [`rules.md`](rules.md) | The full rules with test cases in words |
| [`rules_reference.py`](rules_reference.py) | The rules in executable form; needs only Python 3 |
| [`test_cases.json`](test_cases.json) | 152 cases, those of the rules included |
| [`sample_games.jsonl`](sample_games.jsonl) | 215 sample games |
| [`engine.md`](engine.md) | How the engine deals with hidden kings, the shared pool and the counters |
| [`network.md`](network.md) | Network, training records, self-play |

When anything disagrees, `rules_reference.py` decides. To check it against the cases and the games: `python3 docs/rules_reference.py --perft`. `tests/stonefish_referee.py` compares the C++ referee with it,
`tests/stonefish_uci.py` the engine.

## Fields of a case

| Field | Meaning |
|---|---|
| `name` | The case: `12` is case 12 of the rules, `kings-up/12` case 12 of those with both kings revealed |
| `fen` | Starting position; the start position if absent |
| `moves`, `times` | The moves, repeated `times` times. The game must not end before the last move |
| `rejected` | The last move must be refused |
| `outcome` | `[winner 1/2 or null, reason]`; `null` means the game goes on |
| `legal`, `quiet`, `own_quiet` | Legal move count (10-move limit included), quiet counter and the two own counters, after the last move |
| `check`, `mover_exposed` | Whether the side to move is in check; whether the side that just moved left its king capturable |
| `homes_after` | The reveal squares of the Red and Black kings |
| `fen_after`, `fen_red`, `fen_black` | FEN of the referee, of Red, of Black |
| `kind` | `"threats"`: the case is a `board` with the squares that `side` threatens under the chase rule (`threats`), given the reveal squares `homes` |
| `artificial` | Fewer face-down pieces than hidden kings, which cannot happen: an engine that checks FENs strictly refuses the position, and rightly so |

In `sample_games.jsonl`, `legal[i]` is the legal move count **before** move `i`, and `final` holds the FENs of the referee, Red, Black and a spectator. Many positions were built at random, so real games
cannot reach them (soldiers revealed on the last rank, missing pieces), but their FENs are well formed.

## Design decisions

1. **"No king in sight" is not an error.** `kingSq = −1` is a normal state; every use of `kingSq` must check for it.
2. **Capturing a face-down piece is a chance node** with two outcomes that end the game.
3. **The probability of hitting a king is 1/(face-down pieces on the board)**, not 1/(pool total): see [`engine.md`](engine.md), section 3.

## Status

- Done: the referee, the position and UCI, the search, the hand-written evaluation, self-play and the trainer. Perft from the start with each face-down piece as its square's role is
  **50 / 2,488 / 119,536**.
- Done: a network that beats the hand-written evaluation at equal time, by 62 Elo (95% interval 39 to 86; 850 games at 15 ms per move). It is published under `refs/assets/net` and the build embeds it.

## Still to be decided

- **Luck when measuring strength.** Of 500 random games, 75 ended by a side capturing its own king. Two engines close in strength will need many games before SPRT concludes.
- **The bot's appetite for risk.** An engine that maximises expectation captures face-down pieces as soon as it pays, even on the first move. To a human, a bot that loses on move 1 looks broken.
  Let the lower levels avoid such moves in move selection, not in the search.
