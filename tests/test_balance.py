"""host/tools/balance.py: sets the balance on every program that answers and stores it."""
import socket
import struct
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "host" / "tools"))
import balance  # noqa: E402


def fake_sclang(got: list) -> int:
    """A UDP port that answers /openxen/balance <f> like sc_start.scd (clipped to -1..1)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    s.settimeout(3)

    def serve():
        with s:
            data, addr = s.recvfrom(1024)
            assert data.startswith(b"/openxen/balance\0")
            value = struct.unpack(">f", data[-4:])[0]
            got.append(value)
            s.sendto(balance.osc("/openxen/balance.reply", max(-1, min(1, value))), addr)

    threading.Thread(target=serve, daemon=True).start()
    return s.getsockname()[1]


def test_sets_running_programs_and_stores_the_value(tmp_path, monkeypatch, capsys):
    got: list = []
    port = fake_sclang(got)
    monkeypatch.setattr(balance, "FILE", tmp_path / "balance.txt")
    monkeypatch.setattr(balance, "PROGRAMS", {"piano": port, "tabla": 1})   # tabla: nothing there
    assert balance.main(["0.25"]) == 0
    assert got == [0.25]
    assert (tmp_path / "balance.txt").read_text() == "0.25\n"
    out = capsys.readouterr().out
    assert "piano      balance 0.25" in out
    assert "tabla      not running" in out


def test_clips_and_fails_when_nothing_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(balance, "FILE", tmp_path / "balance.txt")
    monkeypatch.setattr(balance, "PROGRAMS", {"piano": 1})
    assert balance.main(["3"]) == 1
    assert (tmp_path / "balance.txt").read_text() == "1\n"


def test_reply_parsing_ignores_other_messages():
    assert balance.reply_value(balance.osc("/openxen/balance.reply", -0.5)) == -0.5
    assert balance.reply_value(balance.osc("/openxen/level", 1.0)) is None
