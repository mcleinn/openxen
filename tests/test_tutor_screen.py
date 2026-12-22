"""The player's screen as a live stream: the legend and the interval contour chart (screen.py)."""
from __future__ import annotations

import json
import queue
import sys
import time
from pathlib import Path

import anyio
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "host"))
from tutor import screen as screen_mod  # noqa: E402
from tutor.sample import sample_setup  # noqa: E402
from tutor.session import Tutor, TutorError  # noqa: E402
from tutor.theory import tuning_for  # noqa: E402
from tutor.xt import FakeXentool  # noqa: E402

TWINKLE = {"title": "Twinkle", "tempo_bpm": 240, "meter": "4/4",
           "rh": [{"note": n, "beats": 1} for n in ("C4", "C4", "G4", "G4", "A4", "A4")] + [{"note": "G4", "beats": 2}],
           "lh": [{"note": "C3", "beats": 4}, {"note": "F3", "beats": 2}, {"note": "C3", "beats": 2}]}


@pytest.fixture()
def setup():
    fake = FakeXentool(sample_setup(31, (0, 1, 2, 3, 4)))
    t = Tutor(fake)
    yield t, fake, t.screen.subscribe()
    t.stop()
    t.pump.stop()


def drain(q, until=None, timeout=3.0):
    """Events from the queue until one of type `until` (or the queue stays empty)."""
    out, end = [], time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            ev = q.get(timeout=0.05)
        except queue.Empty:
            if until is None:
                break
            continue
        out.append(ev)
        if until and ev["type"] == until:
            break
    return out


def press(t, fake, name):
    key = t.keyboard.keys_for_pitch(tuning_for(31).parse(name)[0])[0]
    fake.press(key.board, key.key)
    time.sleep(0.03)
    fake.release(key.board, key.key)
    time.sleep(0.03)


def test_short_moves():
    t = tuning_for(31)
    assert [screen_mod.short_move(t, s) for s in (18, -18, 5, 8, 9, 10, 25, 31)] == ["P5", "P5", "M2", "m3", "n3", "M3", "h7", "P8"]


def test_a_new_page_gets_the_state_and_the_legend_follows_the_lights(setup):
    t, fake, q = setup
    first = drain(q)
    assert [e["type"] for e in first] == ["settings", "legend"] and first[1]["show"] is False
    t.set_lights([{"note": "C4", "role": "root", "keys": "exact"}, {"note": "vE4", "color": "yellow", "keys": "exact"}],
                 labels={"yellow": "the in-between third"})
    legends = [e for e in drain(q) if e["type"] == "legend"]
    assert len(legends) == 1 and [r["meaning"] for r in legends[0]["rows"]] == ["root: C", "the in-between third"]


def test_a_score_is_sent_whole_with_its_clock_and_its_changes(setup):
    t, fake, q = setup
    drain(q)
    t.play_score(score=TWINKLE, output={"rh": "keys", "lh": "sound"}, repeat=0, colors={"G": "blue"})
    evs = drain(q, until="clock")
    chart = next(e for e in evs if e["type"] == "chart")
    assert chart["mode"] == "clock" and chart["edo"] == 31 and chart["repeat"] == 0
    rh = [n for n in chart["notes"] if n["s"] == "upper"]
    assert [n["n"] for n in rh] == ["C4", "C4", "G4", "G4", "A4", "A4", "G4"]
    assert [n.get("mv") for n in rh] == [None, None, ["P5", 18], None, ["M2", 5], None, ["M2", -5]]       # only where the pitch moves
    assert rh[2]["c"] == "#005AFF" and rh[0]["c"] == "#FFFFFF"       # lit: in its colour (G blue by rule, the rest white)
    assert all(n["c"] is None for n in chart["notes"] if n["s"] == "lower")                  # sounded, not lit
    assert chart["notes"][0]["t"] == 0.0 and rh[1]["t"] == pytest.approx(0.25)
    clock = evs[-1]
    assert clock["rate"] == 1.0 and not clock["paused"] and clock["pos"] < 0.05
    t.play_score("tempo", speed=0.5)
    clock = drain(q, until="clock")[-1]
    assert clock["rate"] == 0.5
    t.play_score("pause")
    assert drain(q, until="clock")[-1]["paused"] is True
    t.play_score("stop")
    assert drain(q, until="chart_end")[-1]["type"] == "chart_end"


def test_at_the_players_pace_the_chart_waits_with_them_and_hears_the_keys(setup):
    t, fake, q = setup
    drain(q)
    t.play_score(score={"rh": [{"note": "C4"}, {"note": "E4"}, {"note": "G4"}]}, advance="player")
    evs = drain(q, until="at")
    chart = next(e for e in evs if e["type"] == "chart")
    assert chart["mode"] == "player" and evs[-1]["i"] == [0]
    t0 = time.monotonic()
    press(t, fake, "C4")
    got = drain(q, until="at")
    got += drain(q)             # the key and the next note come from two threads: either may be first
    pressed = next(e for e in got if e["type"] == "press")
    assert pressed["n"] == "C4" and pressed["on"] is True
    assert [e["i"] for e in got if e["type"] == "at"] == [[1]]
    assert time.monotonic() - t0 < 0.5
    press(t, fake, "D4")                    # a wrong note: heard, still waiting for E4
    assert any(e["type"] == "press" and e["n"] == "D4" for e in drain(q))
    assert t.screen.at == [1]


def test_a_key_reaches_the_stream_at_once(setup):
    t, fake, q = setup
    drain(q)
    key = t.keyboard.keys_for_pitch(4 * 31)[0]
    delays = []
    for _ in range(10):
        start = time.monotonic()
        fake.press(key.board, key.key)
        ev = q.get(timeout=1)
        delays.append(time.monotonic() - start)
        assert ev["type"] == "press" and ev["on"] is True
        fake.release(key.board, key.key)
        q.get(timeout=1)
    assert max(delays) < 0.05


def test_demo_and_exercise_charts(setup):
    t, fake, q = setup
    drain(q)
    t.demo([{"note": "C4"}, {"rest": True, "beats": 1}, {"notes": ["E4", "G4"]}], tempo_bpm=240, beats_per_step=1)
    evs = drain(q, until="chart_end")
    chart = next(e for e in evs if e["type"] == "chart")
    assert [(n["n"], n["t"], n.get("ch", False)) for n in chart["notes"]] == [("C4", 0.0, False), ("G4", 0.5, False), ("E4", 0.5, True)]
    assert [round(e["pos"], 2) for e in evs if e["type"] == "clock"] == [0.0, 0.5]
    assert chart["notes"][1]["mv"] == ["P5", 18]


def test_the_teacher_sets_the_view_and_points_at_notes(setup):
    t, fake, q = setup
    with pytest.raises(TutorError, match="no chart"):
        t.chart("note", at=1, text="the leap")
    t.play_score(score=TWINKLE, output="keys", repeat=0)
    drain(q, until="clock")
    out = t.chart("set", view="rhythm")
    assert out["screen"]["view"] == "rhythm" and out["chart"]["notes"] == 10
    assert drain(q, until="settings")[-1]["view"] == "rhythm"
    t.chart("note", at={"bar": 1, "beat": 3}, text="the leap: a fifth")
    notes = drain(q, until="notes")[-1]["items"]
    assert notes == [{"at": 3, "text": "the leap: a fifth", "pin": False}]      # 0 C4, 1 C3 (bass), 2 C4, 3 G4
    t.chart("mark", at=3, to=5)
    assert drain(q, until="marks")[-1]["items"] == [{"from": 2, "to": 4}]
    with pytest.raises(TutorError, match="60 characters"):
        t.chart("note", at=1, text="x" * 80)
    with pytest.raises(TutorError, match="view must be"):
        t.chart("set", view="sideways")
    t.chart("clear")
    assert t.screen.notes == [] and t.screen.marks == []


def test_the_stream_is_served_as_server_sent_events_behind_the_token(setup):
    from tutor import server as tutor_server
    t, fake, q = setup
    app = tutor_server.build_app(t, "0.0.0.0", "tok")
    sent = []

    async def go(headers):
        async def receive():
            await anyio.sleep(10)
            return {"type": "http.disconnect"}

        async def send(message):
            sent.append(message)
        with anyio.move_on_after(1.0):
            await app({"type": "http", "method": "GET", "path": "/screen", "headers": headers}, receive, send)
    anyio.run(go, [])
    assert sent[0]["status"] == 401
    sent.clear()
    anyio.run(go, [(b"authorization", b"Bearer tok")])
    assert sent[0]["status"] == 200 and (b"content-type", b"text/event-stream") in sent[0]["headers"]
    events = [json.loads(m["body"][6:]) for m in sent[1:] if m.get("body", b"").startswith(b"data: ")]
    assert [e["type"] for e in events][:2] == ["settings", "legend"]


# --- the player's notes on the chart, judged by the tutor ---

def played_events(q, n, timeout=2.0):
    out, end = [], time.monotonic() + timeout
    while len(out) < n and time.monotonic() < end:
        try:
            ev = q.get(timeout=0.05)
        except queue.Empty:
            continue
        if ev["type"] == "played":
            out.append(ev)
    return out


def test_at_the_players_pace_each_key_is_judged_against_the_note_waited_for(setup):
    t, fake, q = setup
    t.play_score(score={"rh": [{"note": "C4"}, {"note": "E4"}, {"note": "G4"}]}, advance="player")
    drain(q, until="at")
    press(t, fake, "C4")
    press(t, fake, "D4")            # wrong: E4 was waited for, two notes... five steps lower
    press(t, fake, "E4")
    got = played_events(q, 3)
    assert [(e["n"], e["ok"], e["i"], e["dy"]) for e in got] == [("C4", True, 0, 0), ("D4", False, 1, -5), ("E4", True, 1, 0)]


def test_on_the_clock_a_key_is_the_note_of_its_pitch_near_in_time(setup):
    t, fake, q = setup
    t.play_score(score={"tempo_bpm": 60, "rh": [{"note": "C4"}, {"note": "E4"}, {"note": "G4"}]}, output="keys")
    drain(q, until="clock")
    time.sleep(0.35)                # the clock starts 0.3 s after the call
    press(t, fake, "C4")
    time.sleep(0.9)                 # now E4 is due
    press(t, fake, "F4")
    got = played_events(q, 2)
    assert got[0]["ok"] is True and got[0]["i"] == 0 and abs(got[0]["off"]) < 0.25
    assert got[1]["ok"] is False and got[1]["i"] == 1 and got[1]["dy"] == 3 and got[1]["pos"] > 0.9
    t.play_score("stop")


def test_in_an_exercise_wrong_keys_are_marked_against_the_step(setup):
    import threading
    t, fake, q = setup

    def player():
        time.sleep(0.4)
        for name in ("D4", "C4", "E4"):
            press(t, fake, name)
            time.sleep(0.15)
    threading.Thread(target=player, daemon=True).start()
    out = t.run_exercise([{"note": "C4"}, {"note": "E4"}], hints="always", timeout_s=6, pause_s=0)
    assert out["outcome"] == "finished"
    got = [e for e in drain(q) if e["type"] == "played"]
    assert [(e["n"], e["ok"], e["dy"]) for e in got] == [("D4", False, 5), ("C4", True, 0), ("E4", True, 0)]
