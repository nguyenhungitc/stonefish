"""ctypes interface to the referee of chaotic jieqi (tools/native/stonefish, the library BUILD/lib/libstonefish_rules.so).

A StonefishGame holds the true pool. Send players only what fen() and record() give for their own Viewer.
"""
import ctypes as ct
from dataclasses import dataclass
from enum import IntEnum
import hashlib
import os
from pathlib import Path

ABI = 2


class RefereeUnavailable(FileNotFoundError):
    pass


class RefereeError(ValueError):
    pass


class Viewer(IntEnum):
    REFEREE = 0  # the true pool: never for a player
    RED = 1
    BLACK = 2
    SPECTATOR = 3


class Verdict(IntEnum):
    ACCEPTED = 0
    GAME_OVER = 1
    BAD_TEXT = 2
    ILLEGAL_MOVE = 3
    BAD_LETTERS = 4


@dataclass(frozen=True, slots=True)
class State:
    red_to_move: bool
    outcome: tuple[int | None, str] | None  # (winner 1 Red / 2 Black / None a draw, reason); None while the game is on
    quiet: int
    own_quiet: tuple[int, int]
    check: bool          # the side to move is in check
    mover_exposed: bool  # the side that just moved left its king capturable
    plies: int


class _State(ct.Structure):
    _fields_ = [(name, ct.c_int32) for name in ("side", "over", "winner", "quiet", "red_quiet", "black_quiet", "check",
                                                "mover_exposed")] + [("plies", ct.c_uint32), ("reason", ct.c_char * 24)]


DARK_SQUARES = tuple(s for s, p in enumerate("RNBAKABNR" + "." * 10 + "C.....C." + "P.P.P.P.P") if p != ".")
DARK_SQUARES += tuple(89 - s for s in DARK_SQUARES)


def deal(seed):
    """The pieces under the 32 face-down ones, {square: letter in the case of its colour}: one shuffle of the whole
    pool (SHA-256 stream, no modulo bias), the same for a seed on every machine. Referee-only truth."""
    if type(seed) is not int or not 0 <= seed < 2**64:
        raise ValueError("seed must be a uint64")
    pieces, words, block = list("RRNNBBAACCPPPPPKrrnnbbaaccpppppk"), [], 0
    for i in range(len(pieces) - 1, 0, -1):
        while True:
            if not words:
                digest = hashlib.sha256(b"stonefish/setup/v1\0" + seed.to_bytes(8, "little") + block.to_bytes(8, "little"))
                words = [int.from_bytes(digest.digest()[k:k + 4], "little") for k in range(0, 32, 4)]
                block += 1
            word = words.pop()
            if word < 2**32 // (i + 1) * (i + 1):
                break
        j = word % (i + 1)
        pieces[i], pieces[j] = pieces[j], pieces[i]
    return dict(zip(DARK_SQUARES, pieces))


def square_name(square):
    return "abcdefghi"[square % 9] + str(square // 9)


class StonefishRules:
    def __init__(self, library_path=None):
        path = library_path or os.environ.get("STONEFISH_NATIVE_LIBRARY")
        if not path:
            build = Path(__file__).resolve().parents[2] / "build"
            path = next((p for p in (build / "lib/libstonefish_rules.so", build / "lib/libstonefish_rules.dylib",
                                     build / "bin/stonefish_rules.dll") if p.is_file()), None)
        if path is None or not Path(path).is_file():
            raise RefereeUnavailable("Build the repository with CMake (the library lands in build/lib), or set "
                                     "STONEFISH_NATIVE_LIBRARY")
        lib = self._lib = ct.CDLL(str(Path(path).resolve()))
        if lib.stonefish_abi_version() != ABI:
            raise RefereeError("the referee library has another ABI version")
        lib.stonefish_game_destroy.argtypes, lib.stonefish_game_destroy.restype = [ct.c_void_p], None
        error, text = [ct.c_char_p, ct.c_size_t], [ct.c_char_p, ct.c_size_t]
        for name, arguments in {
            "stonefish_game_create": [ct.c_char_p, ct.POINTER(ct.c_void_p)],
            "stonefish_game_play": [ct.c_void_p, ct.c_char_p, ct.POINTER(ct.c_int)],
            "stonefish_game_legal_moves": [ct.c_void_p, ct.POINTER(ct.c_uint16), ct.c_size_t, ct.POINTER(ct.c_size_t)],
            "stonefish_game_state": [ct.c_void_p, ct.POINTER(_State)],
            "stonefish_game_fen": [ct.c_void_p, ct.c_int] + text,
            "stonefish_game_record": [ct.c_void_p, ct.c_size_t, ct.c_int] + text,
            "stonefish_threats": [ct.c_char_p, ct.c_size_t, ct.c_int, ct.c_int, ct.c_int, ct.POINTER(ct.c_uint8)],
            "stonefish_perft": [ct.c_void_p, ct.c_int, ct.POINTER(ct.c_uint64)],
        }.items():
            function = getattr(lib, name)
            function.argtypes, function.restype = arguments + error, ct.c_int

    def call(self, name, *arguments):
        error = ct.create_string_buffer(256)
        status = getattr(self._lib, name)(*arguments, error, len(error))
        if status != 0:
            raise RefereeError(f"{name} failed ({status}): {error.value.decode()}")

    def threats(self, board, red, homes):
        """Squares that this side threatens under the chase rule. board: 90 letters, rank 0 first; homes: the squares
        where the Red and the Black king were revealed, -1 while face down."""
        cells = (ct.c_uint8 * 90)()
        self.call("stonefish_threats", board.encode("ascii"), len(board), 0 if red else 1, *homes, cells)
        return {s for s in range(90) if cells[s]}


class StonefishGame:
    """One game, from the start position or a FEN. One owner and one thread; use `with` or close()."""

    def __init__(self, rules, fen=None):
        self._rules, self._handle = rules, ct.c_void_p()
        rules.call("stonefish_game_create", None if fen is None else fen.encode("utf-8"), ct.byref(self._handle))

    def close(self):
        handle, self._handle = getattr(self, "_handle", None), None
        if handle:
            self._rules._lib.stonefish_game_destroy(handle)

    __del__ = close

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _call(self, name, *arguments):
        if not self._handle:
            raise RefereeError("the game is closed")
        self._rules.call(name, self._handle, *arguments)

    def play(self, move):
        """Play a move with all its letters. Unless the verdict is ACCEPTED, the game is unchanged."""
        verdict = ct.c_int()
        self._call("stonefish_game_play", move.encode("utf-8"), ct.byref(verdict))
        return Verdict(verdict.value)

    def legal_moves(self):
        moves, count = (ct.c_uint16 * 512)(), ct.c_size_t()
        self._call("stonefish_game_legal_moves", moves, len(moves), ct.byref(count))
        return [square_name(m // 90) + square_name(m % 90) for m in moves[:count.value]]

    def state(self):
        s = _State()
        self._call("stonefish_game_state", ct.byref(s))
        return State(s.side == 0, (s.winner or None, s.reason.decode()) if s.over else None, s.quiet,
                     (s.red_quiet, s.black_quiet), bool(s.check), bool(s.mover_exposed), s.plies)

    def _text(self, name, *arguments):
        text = ct.create_string_buffer(512)
        self._call(name, *arguments, text, len(text))
        return text.value.decode("ascii")

    def fen(self, viewer):
        return self._text("stonefish_game_fen", int(viewer))

    def record(self, ply, viewer):
        return self._text("stonefish_game_record", ply, int(viewer))

    def perft(self, depth):
        paths = ct.c_uint64()
        self._call("stonefish_perft", depth, ct.byref(paths))
        return paths.value
