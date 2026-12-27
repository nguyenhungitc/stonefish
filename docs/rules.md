# Rules of chaotic jieqi

Xiangqi in which every piece starts face down, **the kings too**. All 32 pieces of both sides are shuffled into one shared pool, and a revealed piece belongs to the side of its
colour. A king's palace is wherever the king is revealed, and the game is won by capturing the king.

In this document **a move** is one turn of one side. [`rules_reference.py`](rules_reference.py) holds the same rules in executable form and decides when anything disagrees.

## 1. Setup

- 9 × 10 board as in xiangqi. Files `a`–`i`, ranks `0`–`9` counted from Red's side. Red moves first.
- Each side has **16 face-down pieces** on its 16 start squares, the king squares `e0` and `e9` included. Written `X` (Red) and `x` (Black).
- The **shared pool** has 32 pieces: for each colour 1 king, 2 rooks, 2 horses, 2 elephants, 2 advisors, 2 cannons, 5 soldiers.
- At the start nobody knows where either king is. The Red king may lie under one of Black's face-down pieces, and the other way round.

## 2. Movement

### Face-down pieces
- Belong to the side that owns the start square; only that side may move them.
- Move and capture as the piece that starts on that square. A face-down advisor stays in the home palace, a face-down elephant does not cross the river.
- The face-down piece on `e0` or `e9` moves like a king: one square sideways or straight, inside the **home palace** (files `d`–`f`, ranks `0`–`2` for Red, `7`–`9` for
  Black). It cannot capture the way facing kings do.
- Both sides may capture any face-down piece, including those on their own side.
- After moving, the piece must be revealed on the square it reached. Revealing in place is not allowed.

### Face-up pieces
- Rooks, horses and cannons move as in xiangqi. Revealed advisors and elephants roam the whole board; the elephant's eye still blocks.
- A soldier moves straight before the river, also sideways after it, never backwards. "Across the river" follows the soldier's true colour.
- A king moves one square sideways or straight, inside **its own palace** (section 3).

### Legal moves
- A legal move follows the piece's movement and does not go to a square holding an own **face-up** piece.
- **Moves that lose the king are allowed**: ignoring a check, breaking a pin, stepping into an attack, leaving the kings facing.
- **In check** means that an enemy piece could capture the **revealed** king, facing kings included. Being in check does not restrict the moves.
- A side whose king is still face down is **never in check**.

## 3. King and palace

### Palace
- When a king is revealed, its palace is the 3 × 3 area **centred on the reveal square**. At the edge of the board it is shifted inwards to stay 3 × 3.
- The palace is **fixed for the rest of the game**; it does not move with the king.

| Revealed on file | Palace files | | Revealed on rank | Palace ranks |
|---|---|---|---|---|
| `a`, `b` | `a`–`c` | | `0`, `1` | `0`–`2` |
| `c`–`g` | that file and its two neighbours | | `2`–`7` | that rank and its two neighbours |
| `h`, `i` | `g`–`i` | | `8`, `9` | `7`–`9` |

- A palace can be anywhere, also across the river or on the opponent's side. The two palaces may overlap.
- A palace confines only its own king. All other pieces, the enemy king included, enter and leave it freely.

### Who reveals the king
- A king always belongs to the side of its colour, whoever reveals it. If Red reveals the Black king, it belongs to Black and stands on the square reached.
- Revealing a king does not end the game, even if that king can be captured there.

### Facing kings
- Two **revealed** kings on the same file **or the same rank** with no piece between them (face up or face down) are facing.
- The side to move may capture the enemy king with its own, even though that leaves the palace.
- So when revealing a king, of either side, makes the kings face, **the opponent of the player who revealed it** gets to capture first.

## 4. Reveals and captures

- On a reveal the referee draws one piece uniformly at random from the whole pool and removes it from the pool.
- When a face-down piece is captured, the referee also draws a piece from the pool to identify it. That piece leaves the game.
- When a face-down piece captures a face-down piece there are two draws without replacement: the revealed piece first, the captured piece second.
- Capturing a face-down piece on one's own side is a **capture** like any other.
- Revealing a piece of the same colour as the captured one, or capturing a face-down piece that turns out to be of one's own colour, is legal.

## 5. Capturing a king

Checked right after the move, before every other ending:

| Captured piece | Result | Reason |
|---|---|---|
| The **enemy** king, face up or face down | The mover **wins at once** | `king-captured` |
| The mover's **own** king, still face down | The mover **loses at once** | `own-king-captured` |

- Nothing protects a face-down king: any capture of a face-down piece can hit a king, even on the first move, even on one's own side.
- Only the **captured** piece matters. Whatever the mover reveals, even a king, does not change the result.
- One's own revealed king cannot be captured, since it is an own face-up piece.
- **Checkmate does not end the game.** The mated side still makes a move, and the opponent has to capture the king to win.
- Revealing an enemy piece that attacks one's own king **does not lose at once**. It loses only if the opponent sees it and captures the king; if they miss it, the game goes on.

### Consequences worth knowing
- While both kings are face down and the pool has N pieces, capturing a face-down piece wins at once with probability 1/N and loses at once with probability 1/N. On the first
  move N = 32.
- A side whose own king is **revealed** no longer risks losing at once by capturing face-down pieces. If the enemy king is revealed and one's own is still face down, such a capture
  can only lose at once, never win at once.
- If a single face-down piece is left on the board and one king has not appeared, that piece is certainly that king.

## 6. The 10-move limit

Judged per side, only for a side that **still has at least one own face-down piece** on the board.

- Each side has a counter, starting at 0. A reveal or a capture sets the mover's counter to 0, any other move adds 1, up to 10.
- When a side runs out of face-down pieces (the last one revealed, captured by itself or by the opponent), its counter goes to 0 and it is no longer limited.
- Capturing a face-down piece on one's own side also fulfils the duty. This limit never leaves a side "without moves".
- A side may make at most **10 moves in a row** without a reveal or a capture. **The 11th must be a reveal or a capture.** The referee refuses other moves; the player chooses again
  and does not lose for it.

The only exemption, with the counter at 10: if **the own king is revealed** and every reveal or capture loses it (after the move, before the reveal, the
opponent could capture the king; the piece that just moved counts as a blocker on its target square), the side moves freely. The counter stays at 10, and the duty returns as soon as a
reveal or capture that keeps the king exists. While bound, any reveal or capture is accepted.

**With the own king still face down there is no exemption**, even if the only such moves are captures of face-down pieces, which means having to risk capturing one's own king. If there
is no reveal or capture at all, the side moves freely.

## 7. Repetition

### When two positions are the same
- All pieces of both sides, face up and face down, on the same squares, with the same side to move.
- Swapping two pieces of the same kind and colour gives the same position. For face-down pieces only the side and the square count.
- Palaces need not be compared: a palace does not change once the king is revealed, and every reveal or capture restarts the repetition count.
- The counters of quiet moves do not count.
- The occurrences need not be consecutive. After every reveal or capture the count starts again, and the new position is occurrence 1.

### Verdict
When a position occurs for the **third time**, look at the moves from occurrence 2 to occurrence 3 (the **loop**), in this order:

1. **Perpetual check:** if exactly one side created a **new threat to capture the king** with **every move** in the loop (before the move it could not capture the opponent's revealed
   king, after it can), that side loses, `perpetual-check`.
2. **Perpetual chase:** if exactly one side commits a perpetual chase, that side loses, `perpetual-chase`.
3. **Otherwise**, also when both sides offend: the side that just made occurrence 3 **loses** if it still has own face-down pieces (`repetition-loss`), and it is a **draw** if it has none
   (`repetition`).

### Perpetual chase
A side **commits a perpetual chase** when **every move** it makes in the loop creates a **new threat** on **the same** enemy piece.

- **New threat:** before the move the side did not threaten that piece, after it does. A piece that stands still and already threatened it does not count. A move that opens the way for
  another piece's threat does count.
- **The same piece:** the piece itself is followed as it moves. Two pieces of the same kind are different pieces.
- If **any move in the loop creates a new threat to capture a king**, by either side, chases are not considered.
- Only threats on enemy pieces count, not on face-down pieces of one's own side.

A side **threatens** a piece when one of its pieces can capture it right away without leaving its own king in check, except that:

1. Kings and soldiers may chase: a capture by a king or a soldier does not count.
2. A threatened king (that is a check) or a soldier that has not crossed the river does not count.
3. If the capturing piece is pinned, the threat counts only against the very piece that pins it. Pins caused by facing kings count along files and ranks.
4. A **protected** piece does not count. Protected means that the capturer can be recaptured, and the recapture does not leave that side's king in check. A revealed king protects pieces
   inside **its own palace**.
5. Two pieces **of the same kind** that can capture each other do not count, since that offers a trade. If the threatened piece cannot capture back, for example because it is pinned, the
   threat counts.

Exceptions to point 4: these threats **always count**, even if the threatened piece is protected:
- a horse or a cannon threatening a rook;
- an advisor or an elephant threatening a rook, a horse or a cannon.

**Face-down pieces** are treated as the piece that starts on their square, whether they threaten, are threatened or protect. For this purpose only, face-down advisors and elephants are
not confined to the palace and their half of the board. A face-down piece on `e0` or `e9` is treated as a home king: its captures are not threats, threats on it do not count, but it does
protect other pieces in the home palace.

A side whose king is still face down has no pinned pieces, and its captures never expose its king.

## 8. End of the game

After each move, check in exactly this order and stop at the first that holds:

| Order | Condition | Result |
|---|---|---|
| 1 | The enemy king was just captured | The mover wins (`king-captured`) |
| 2 | The mover just captured its own face-down king | The mover loses (`own-king-captured`) |
| 3 | The opponent has no legal move | The mover wins (`stalemate`) |
| 4 | Third occurrence of a position | Decided by section 7 |
| 5 | 80 quiet moves in a row | Draw (`move-limit`) |

- Condition 3 includes an opponent with **no pieces of its own** left on the board because its king still lies under one of the mover's face-down pieces. This is very rare.
- Condition 3 ignores the 10-move limit.
- A **quiet move** neither captures nor reveals; both sides' moves are counted together. A capture or a reveal starts the count again from 0.
- There is no draw for lack of material: the game goes on until a repetition, 80 quiet moves, or the capture of a king.

## 9. What each side knows

- Revealed pieces: both sides see them, kings and their palaces included.
- A captured face-down piece: only the capturer learns what it was.
- Capturing a face-down king ends the game, so both sides learn at once that it was a king. Conversely, if the game goes on, everyone knows that the captured face-down piece was
  **not a king**.
- The pool sent to each side holds every piece that side has not seen, so it can be larger than the number of face-down pieces on the board. **Never send the true pool to a player.**
- While the game is on, the record sent to the capturer's opponent and to spectators must hide the letter of a captured face-down piece.

## 10. Move record and Position

### Move record
`<from><to>[revealed piece][captured face-down piece]`

- Letters: `K` king, `R` rook, `N` horse, `B` elephant, `A` advisor, `C` cannon, `P` soldier. Uppercase is Red, lowercase is Black, always by the piece's **true colour**.
- A face-down mover must carry the letter of the revealed piece. The capture of a face-down piece must carry the letter of the captured piece. A full record that lacks a letter is refused.
- Letters are read by **position**, not by case. Face-down mover: the first letter is the revealed piece, the second (if any) the captured one. Face-up piece capturing a face-down piece: the
  only letter is the captured piece.

| Record | Meaning |
|---|---|
| `e3e4K` | Red moves the face-down piece on `e3` and reveals the Red king; its palace is `d3`–`f5` |
| `e3e4k` | Red moves the face-down piece on `e3` and reveals the Black king, which now belongs to Black |
| `b2b9nk` | The face-down piece on `b2` captures the one on `b9`: it reveals a Black horse, the captured piece is the Black king. Red wins |
| `e0d0RK` | The face-down piece on `e0` captures the own-side one on `d0` and hits the Red king. Red loses |

### Position
`<board> <w|b> <pool> <quiet moves> <move number> <Red counter> <Black counter> <Red king's reveal square> <Black king's reveal square>`

- The board goes from rank 9 to rank 0, with `X` and `x` for face-down pieces; `w` or `b` is the side to move.
- The **pool** is a series of `<letter><count>` pairs, Red before Black, each colour in the order `R A C P N B K`. Kinds that are used up are left out; an empty pool is `-`.
- The pool total equals the number of face-down pieces on the board; as one side sees it, it is greater or equal.
- The counters are those of section 6, from 0 to 10.
- The last two fields are the squares where the kings were revealed, `-` while face down. The palace follows from that square by section 3.

Start position:

```
xxxxxxxxx/9/1x5x1/x1x1x1x1x/9/9/X1X1X1X1X/1X5X1/9/XXXXXXXXX w R2A2C2P5N2B2K1r2a2c2p5n2b2k1 0 1 0 0 - -
```

After `a3a4K e6e5p`:

```
xxxxxxxxx/9/1x5x1/x1x3x1x/4p4/K8/2X1X1X1X/1X5X1/9/XXXXXXXXX w R2A2C2P5N2B2r2a2c2p4n2b2k1 0 2 0 0 a4 -
```

### Implementation notes
- The board may lack one or both kings while the game is on. "No king in sight" does not mean captured or in check.
- One side can have up to 32 pieces and the other none.
- When a game ends by king capture, the final position lacks that king.
- A Position has no history, so judging repetition needs the moves as well.

## 11. Test cases

Cases 1–25 start from the start position.

| # | Moves | Expected result |
|---|---|---|
| 1 | `b2b9nk` | Red wins, `king-captured` |
| 2 | `b2b9nK` | Red loses, `own-king-captured` |
| 3 | `b2b9Kk` | Red wins: only the captured piece matters |
| 4 | `b2b9kK` | Red loses: only the captured piece matters |
| 5 | `b2b9kN` | The game goes on, the Black king is on `b9`, palace `a7`–`c9` |
| 6 | `b2b9nP` | The game goes on; Black and spectators see only `b2b9n` |
| 7 | `b2b9n` | Refused, the letter of the captured piece is missing |
| 8 | `e0d0RK` | Capturing an own-side face-down piece hits the own king: Red loses, `own-king-captured` |
| 9 | `e0d0Rp` | Legal, the game goes on |
| 10 | `e0e1R` | Legal, the face-down piece on the king square moves one square |
| 11 | `e0e2R` | Refused |
| 12 | `e3e4K` | The game goes on, Red's palace is `d3`–`f5` |
| 13 | `e3e4k` | The game goes on, Black's palace is `d3`–`f5`, the king belongs to Black |
| 14 | `a0a1K` | Red's palace is `a0`–`c2` (shifted inwards) |
| 15 | `e3e4K e6e5k` | The kings face, the game goes on, Red to move |
| 16 | `e3e4K e6e5k e4e5` | Red wins, `king-captured` |
| 17 | `a3a4K i6i5k a4a5` | Legal, the kings face along a rank |
| 18 | `a3a4K i6i5k a4a5 i5a5` | Black wins, `king-captured`, although the king leaves its palace |
| 19 | `a3a4K e6e5p e3e4r` | Red reveals a Black rook that attacks its own king: the game goes on, Red is in check |
| 20 | `a3a4K e6e5p e3e4r e4a4` | Black wins, `king-captured` |
| 21 | `a3a4K a6a5p a4a5` | Legal, the king captures inside its palace |
| 22 | `a3a4K a6a5p a4a5 i6i5p a5a6` | Refused, `a6` is outside the palace `a3`–`c5` |
| 23 | `e3e4C e6e5p e4e9k` | The cannon captures the face-down piece on `e9` and hits the Black king: Red wins |
| 24 | `e3e4R` | The game goes on, nobody is in check because no king is revealed |
| 25 | `e0e1` | Refused, the letter of the revealed piece is missing |
| 26 | Red's counter is 10, the Red king is face down, the only reveals or captures are captures of face-down pieces; Red neither reveals nor captures | Refused |
| 27 | As 26, but Red captures the face-down piece | Legal, it may hit the own king |
| 28 | Black has no pieces of its own on the board, the Black king is still under one of Red's face-down pieces, Red just moved | Red wins, `stalemate` |
| 29 | A side whose king is face down faces an opponent moving back and forth, third occurrence | Perpetual check is not considered against a face-down king |

### With both kings revealed

These cases start with both kings revealed. They are the `kings-up/<number>` cases of [`test_cases.json`](test_cases.json), which has more of that name.

| # | Position and moves | Expected result |
|---|---|---|
| 8 | Red's counter is 9, Red neither reveals nor captures | Legal, the counter becomes 10 |
| 9 | Red's counter is 10, a safe reveal exists, Red neither reveals nor captures | Refused |
| 10 | As 9, but Red is in check | Refused: a reveal that keeps the king exists, so one must be played |
| 11 | Only the two kings are left | The game goes on |
| 12 | Face-down pieces remain; a Red rook chases an unprotected face-up Black horse with every move; Black makes occurrence 3 | Red loses, `perpetual-chase` |
| 13 | As 12, but the Black horse is always protected and Black still has face-down pieces | Black loses, `repetition-loss` |
| 14 | As 12, but a Red horse chases a protected Black rook | Red loses, `perpetual-chase` |
| 15 | As 12, but the chaser is a Red soldier and Black still has face-down pieces | Black loses, `repetition-loss` |
| 16 | As 12, but one move in the loop is a check and Black still has face-down pieces | Black loses, `repetition-loss` |
| 17 | No face-down pieces, no perpetual check or chase, third occurrence | Draw, `repetition` |
| 18 | A reveal without a capture when the quiet counter is 50 | The counter goes to 0 |
| 19 | Red has no face-down pieces, Black has; Red makes more than 10 moves in a row without a reveal or capture | Legal, Red's counter stays 0 |
| 20 | As 19, but Black's counter is 10, Black has a safe reveal and plays a move that neither reveals nor captures | Refused |
| 21 | Black's counter is 7, Red captures Black's last face-down piece | Black's counter goes to 0, Black is no longer limited |
| 22 | As 13, but Black has no face-down pieces and Red has | Draw, `repetition` |
| 26 | Red moves to a square with an own face-up piece | Refused |
| 27 | The kings face on an open file, Red to move, the Red king captures the Black king | Red wins, `king-captured` |
| 28 | Red's counter is 10, in check or not, every reveal or capture is unsafe, Red neither reveals nor captures | Legal, the counter stays 10 |
| 29 | Red's counter is 10, Red captures an own-side face-down piece and has others left | Legal, Red's counter and the quiet counter go to 0 |
| 30 | Black is checkmated (no safe move) | The game goes on, Black may still move |
| 31 | The Black king already stands in a Red rook's line, both sides shuffle other pieces, Black makes occurrence 3, both have face-down pieces | Black loses, `repetition-loss`; Red is not giving perpetual check |
| 32 | As 31, but neither side has face-down pieces | Draw, `repetition` |
| 33 | A Red rook checks with every move, the Black king runs back and forth and makes occurrence 3 with face-down pieces left | Red loses, `perpetual-check` |
| 34 | As 12, but the Black king already stands in the line of a motionless Red rook | Red loses, `perpetual-chase` |
