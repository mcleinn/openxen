"""Left/right balance of the keyboard's sound: the piano and openxen's tanpura, mridangam, tabla.

    python3 host/tools/balance.py            show the stored balance
    python3 host/tools/balance.py 0.2        more to the right (-1 left only, 0 centre, 1 right only)

Each program started through host/synth/sc_start.scd turns its weaker side down (nothing is
boosted) at the very end of its output, after the meter the tutor's trace reads. The value
takes effect at once and is written to build/run/balance.txt, which every program reads when
it starts. Programs not started through sc_start.scd (the Exquis tanpura, MODEP) keep theirs.

Ports: the piano's command port (XENTOOL_SC_TUNING_PORT, as for play_status.py; 57151 on the
Pi, default 57120) and the command ports of the three synths (57141, 57143, 57145).
"""
from __future__ import annotations

import argparse
import os
import pathlib
import socket
import struct
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]
FILE = REPO / "build" / "run" / "balance.txt"
PROGRAMS = {
    "piano": int(os.environ.get("XENTOOL_SC_TUNING_PORT") or 57120),
    "mridangam": 57141,
    "tabla": 57143,
    "tanpura": 57145,
}


def osc(address: str, *floats: float) -> bytes:
    def pad(b: bytes) -> bytes:
        return b + b"\0" * (4 - len(b) % 4)
    return pad(address.encode()) + pad(("," + "f" * len(floats)).encode()) + b"".join(struct.pack(">f", f) for f in floats)


def reply_value(data: bytes) -> float | None:
    """The float of a /openxen/balance.reply message, else None."""
    end = data.index(b"\0")
    if data[:end] != b"/openxen/balance.reply":
        return None
    i = (end // 4 + 1) * 4
    tend = data.index(b"\0", i)
    tags = data[i + 1:tend]
    i = (tend // 4 + 1) * 4
    if tags[:1] == b"f":
        return struct.unpack(">f", data[i:i + 4])[0]
    if tags[:1] == b"i":
        return float(struct.unpack(">i", data[i:i + 4])[0])
    return None


def ask(port: int, value: float) -> float | None:
    """Set one program's balance; the value it answers with, or None (not running)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(0.5)
        s.bind(("127.0.0.1", 0))
        s.sendto(osc("/openxen/balance", value), ("127.0.0.1", port))
        try:
            while True:
                got = reply_value(s.recv(1024))
                if got is not None:
                    return got
        except (socket.timeout, ConnectionResetError):
            return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("balance", nargs="?", type=float, help="-1 (left only) .. 0 (centre) .. 1 (right only)")
    a = ap.parse_args(argv)
    if a.balance is None:
        print(f"balance {FILE.read_text().strip() if FILE.exists() else '0'} ({FILE})")
        return 0
    value = max(-1.0, min(1.0, a.balance))
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(f"{value:g}\n")
    missing = 0
    for name, port in PROGRAMS.items():
        got = ask(port, value)
        print(f"  {name:10s} {'not running' if got is None else f'balance {got:.2f}'}")
        missing += got is None
    print(f"written to {FILE}")
    return 0 if missing < len(PROGRAMS) else 1


if __name__ == "__main__":
    sys.exit(main())
