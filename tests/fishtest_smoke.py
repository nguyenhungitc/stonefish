#!/usr/bin/env python3
"""Smoke test of fishtest's games (no web page, no Flask): the referee library, built here as fishtest builds it when the
clone has none, the check of an engine, and pairs of games with nodes and with a clock.

  python3 tests/fishtest_smoke.py [build/stonefish]
"""
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fishtest"))
import builder as B  # noqa: E402
import games as G  # noqa: E402


def check(what, ok, detail=""):
    print(f"fishtest_smoke: {what}: {'ok' if ok else 'FAILED'} {detail}")
    if not ok:
        sys.exit(1)


binary = str(Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "build/stonefish").resolve())
side = {"binary": binary, "options": {}}
check("referee library", not (err := G.check_referee()), err)
err = G.check_engine(binary, side, 1, 4)
check("engine", not err, err)
for tc in ("nodes=500", "2+0.02"):
    cfg = {"new": side, "base": side, "threads": 1, "hash": 4, "tc": G.parse_tc(tc), "timemargin": 200, "move_timeout": 60,
           "max_plies": G.MAX_PLIES, "adjudicate": 0, "full_info": False, "plies_min": 2, "plies_max": 6}
    G.worker_init(cfg)
    r = G.play_pair(0, 5)
    faults = r["crashes"], r["time_losses"], r["illegal_moves"]
    check(f"a pair at {tc}", len(r["games"]) == 2 and faults == (0, 0, 0) and "MAX_PLIES" not in "".join(r["games"]),
          f"scores {r['scores']}")
with tempfile.TemporaryDirectory(prefix="stonefish-fishtest-") as data:
    nets = Path(data) / "nets"
    nets.mkdir()
    if (ROOT / "nets" / B.NET_NAME).is_file():
        check("network of the checkout", B.checkout_net(nets) and B.is_network(nets / B.NET_NAME))
    else:
        check("no network in the checkout", not B.checkout_net(nets))
    root = B.__file__
    B.__file__ = str(Path(data) / "fishtest" / "builder.py")  # a clone without build/lib
    (Path(data) / "tools").symlink_to(ROOT / "tools")
    os.environ.pop("STONEFISH_NATIVE_LIBRARY", None)
    lib = B.referee_library(Path(data))
    B.__file__ = root
    check("library built by fishtest", str(lib).startswith(data) and not (err := G.check_referee()), err)
print("fishtest_smoke: pass")
