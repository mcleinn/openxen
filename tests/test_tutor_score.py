"""play_score (host/tutor/score.py, Tutor.play_score) against an in-memory xentool: a teacher's
score compiled into the library's format, played as sound, as key presses only, or both, on a
master clock that is changed while it runs."""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "host"))
from tutor import playalong  # noqa: E402
from tutor import score as S  # noqa: E402
from tutor.osc import Sender  # noqa: E402
from tutor.sample import sample_setup  # noqa: E402
from tutor.session import ROLES, Tutor, TutorError, colour_name  # noqa: E402
from tutor.theory import tuning_for  # noqa: E402
from tutor.xt import FakeXentool  # noqa: E402

T31 = tuning_for(31)

# 20 Dec: major, minor and neutral seventh on C, one bar each, the chord's keys shown in the
# rhythm while the player plays; here as a score the teacher writes
EXERCISE = {
    "title": "major, minor, neutral", "tempo_bpm": 240, "meter": "4/4",
    "voices": {"rh": {"output": "keys"}},
    "sections": {
        "major": {"rh": [{"chord": "C4 major7", "beats": 4}]},
        "minor": {"rh": [{"chord": "C4 minor7", "beats": 4}]},
        "neutral": {"rh": [{"notes": ["C4", "vE4", "G4", "vB4"], "beats": 4}]},
    },
    "form": ["major", "minor", "neutral"],
}


class Log:
    """Every overlay change and note call of the fake, with its time."""

    def __init__(self, fake):
        self.fake, self.overlays, self.notes = fake, [], []
        overlay, notes = fake.overlay, fake.notes

        def logged_overlay(*a, **k):
            overlay(*a, **k)
            self.overlays.append((time.monotonic(), dict(fake.overlay_state), fake.hold))

        def logged_notes(on=None, off=None):
            notes(on=on, off=off)
            self.notes.append((time.monotonic(), list(on or []), list(off or [])))
        fake.overlay, fake.notes = logged_overlay, logged_notes


@pytest.fixture()
def setup():
    fake = FakeXentool(sample_setup(31, (0, 1, 2, 3, 4)))
    log = Log(fake)
    t = Tutor(fake)
    yield t, fake, log
    t.stop()
    t.drone("stop")
    t.pump.stop()


def wait_end(t, timeout=10.0):
    if t._playing:
        t._playing[0].join(timeout)
    assert t._playing is None


def rgb_of(c):
    return Tutor._rgb(c)


# --- compiling ---

def test_a_teachers_score_becomes_bars_in_the_librarys_format():
    piece = S.compile_score({
        "title": "swell", "tempo_bpm": 90, "meter": "3/4",
        "rh": [{"note": "C4", "beats": 1, "dynamic": "p", "hairpin": "crescendo"}, {"note": "D4", "beats": 0.5},
               {"note": "E4", "beats": "1/2"}, {"note": "G4", "beats": 3, "dynamic": "f", "hairpin": "diminuendo", "color": "orange"},
               {"note": "G4", "beats": 1, "tie": True}, {"note": "C4", "beats": 2, "dynamic": "pp", "fermata": True}],
        "lh": [{"chord": "C3 major", "beats": 3, "at": 0}, {"rest": True, "beats": 3}, {"note": "G2", "beats": 3}],
    }, T31, rgb_of)
    bars = piece["score"]
    assert piece["tempi"] == [(1, 90.0)] and [b["length"] for b in bars] == [3.0, 3.0, 3.0] and bars[0]["time"] == "3/4"
    c4 = 4 * 31
    assert bars[0]["staves"]["upper"] == [(0.0, 1.0, [c4]), (1.0, 0.5, [c4 + 5]), (1.5, 0.5, [c4 + 10]), (2.0, 4.0, [c4 + 18])]  # G4 tied: 3 + 1
    assert bars[0]["staves"]["lower"] == [(0.0, 3.0, [c4 - 31, c4 - 21, c4 - 13])]
    assert bars[0]["extra"]["upper"][3]["rgb"] == rgb_of("orange")
    marks = {(m["type"], m.get("value")): m for b in bars for m in b["expression"]}
    assert marks[("crescendo", None)]["to"] == [1, 2.0]         # up to the f
    assert marks[("diminuendo", None)]["to"] == [3, 0.0]        # up to the pp, which stands in bar 3
    assert ("fermata", None) in marks and marks[("dynamic", "pp")]["hand"] == "right"


def test_score_errors_say_where():
    for bad, words in [
        ({"rh": [{"note": "C"}]}, "needs an octave"),
        ({"rh": [{"note": "H4"}]}, "event 1"),
        ({"rh": [{"note": "C4", "beats": 0}]}, "more than 0"),
        ({"rh": [{"note": "C4", "dynamic": "loud"}]}, "dynamic must be one of"),
        ({"rh": [{"note": "C4", "colour": "red"}]}, "unknown colour"),
        ({"sections": {"A": {"rh": [{"note": "C4"}]}}, "form": ["A", "B"]}, "section 'B'"),
        ({"middle": [{"note": "C4"}]}, "give sections"),
        ({"rh": [{"rest": True}]}, "no notes"),
        ({"rh": [{"note": "C4"}], "meter": "4/5"}, "meter"),
    ]:
        with pytest.raises(S.ScoreError, match=words):
            S.compile_score(bad, T31, rgb_of)


# --- playing ---

def test_keys_only_shows_the_rhythm_in_the_teachers_colours_without_a_sound(setup):
    t, fake, log = setup
    t.set_lights([{"note": "C5", "color": "blue"}])         # the teacher's light, back at the end
    rules = {"C": "orange", "E": "yellow", "vE": "yellow", "Eb": "yellow", "G": "blue", "B": "magenta", "vB": "magenta", "Bb": "magenta"}
    out = t.play_score(score=EXERCISE, colors=rules)
    assert out["playing"] == "started" and out["output"] == {"right hand": "keys"} and out["seconds"] == pytest.approx(3.0, abs=0.05)
    assert out["sections"] == ["major: bar 1", "minor: bar 2", "neutral: bar 3"] and "orange" in out["colours"]
    time.sleep(0.5)
    st = t.play_score("status")
    assert st["at"]["bar"] == 1 and st["at"]["section"] == "major"
    wait_end(t)
    assert not any(on for _, on, _ in log.notes)                    # nothing sounded
    shown = [state for _, state, _ in log.overlays if state and len(state) == 4]
    names = []
    for state in shown:
        keys = {k: kid for kid, k in ((kid, (t.keyboard.key(kid).board, t.keyboard.key(kid).key)) for kid in t.keyboard.keys)}
        names.append(sorted(t.keyboard.key(keys[a]).name for a in state))
    assert ["C4", "E4", "G4", "B4"] == sorted(names[0], key=lambda n: ["C4", "E4", "G4", "B4"].index(n))
    assert any("Eb4" in n for n in names) and any("vE4" in n for n in names)
    # each note in its rule's colour, never white
    colours = {colour_name(rgb) for _, state, _ in log.overlays for rgb in state.values()}
    assert {"orange", "yellow", "blue", "magenta"} <= colours and "white" not in colours
    # one change per moment and never the layout flashing up while it ran
    assert fake.brightened == 0 and all(hold for _, state, hold in log.overlays[1:-1])
    assert t.set_lights()["lit"] == {"blue": ["C5"]}                 # the teacher's light is back


def test_sound_and_lights_with_dynamics_a_crescendo_grows(setup):
    t, fake, log = setup
    swell = {"tempo_bpm": 300, "rh": [{"note": n, "beats": 1, **extra} for n, extra in [
        ("C4", {"dynamic": "p", "hairpin": "crescendo"}), ("D4", {}), ("E4", {}), ("F4", {}), ("G4", {"dynamic": "f", "hairpin": "diminuendo"}),
        ("F4", {}), ("E4", {}), ("D4", {}), ("C4", {"dynamic": "pp"})]]}
    out = t.play_score(score=swell, output="both")
    assert out["output"] == {"right hand": "both"}
    wait_end(t)
    vel = [v for _, on, _ in log.notes for _, v, _ in on]
    assert len(vel) == 9 and vel[0] == 52 and vel[4] == 90 and vel[-1] == 40
    assert vel[:5] == sorted(vel[:5]) and vel[4:] == sorted(vel[4:], reverse=True)       # up to f, then down to pp
    assert fake.overlay_state == {}


def test_the_clock_changes_while_it_plays(setup):
    t, fake, log = setup
    long = {"tempo_bpm": 120, "sections": {"A": {"rh": [{"note": "C4", "beats": 1}] * 8}, "B": {"rh": [{"note": "G4", "beats": 1}] * 8}},
            "form": ["A", "B"]}
    t.play_score(score=long, output="keys", repeat=0)
    time.sleep(0.6)
    with pytest.raises(TutorError, match="no section 'C'"):
        t.play_score("jump", section="C")
    out = t.play_score("jump", section="B")
    assert out["at"]["section"] == "B" and out["at"]["bar"] == 3
    out = t.play_score("tempo", tempo_bpm=240)
    assert out["tempo"].startswith("240 beats per minute")
    t.play_score("pause")
    before = len(log.overlays)
    time.sleep(0.4)
    assert t.play_score("status")["paused"] and len(log.overlays) <= before + 1
    t.play_score("resume")
    t.play_score("tempo", speed=0.5, over_beats=4)
    assert t.play_score("status").get("tempo_changing")
    time.sleep(0.3)
    assert t.play_score("status")["playing"] == "yes"            # round and round until stopped
    assert t.play_score("stop") == {"playing": "stopped"} and fake.overlay_state == {}
    with pytest.raises(TutorError, match="nothing is playing"):
        t.play_score("tempo", speed=1)


def test_a_loop_plays_its_passes_and_ends(setup):
    t, fake, log = setup
    t.play_score(score={"tempo_bpm": 400, "rh": [{"note": "C4"}, {"note": "E4"}]}, output="sound", repeat=3)
    wait_end(t)
    struck = [a for _, on, _ in log.notes for a, _, _ in on]
    assert len(struck) == 6 and struck[0] == struck[2] == struck[4]


def test_following_the_drone_starts_with_its_first_string(setup):
    t, fake, log = setup
    t.tanpura = Sender("127.0.0.1", 9)
    t.drone("start", notes=["C3", "G3", "C4", "G3"], pace_s=0.3)
    started = t._drone_clock[0]
    time.sleep(0.4)
    out = t.play_score(score={"tempo_bpm": 60, "rh": [{"note": "C4"}, {"note": "E4"}, {"note": "G4"}, {"note": "E4"}]},
                       output="sound", follow="drone")
    assert "one beat per string" in out["follows"] and out["seconds"] == pytest.approx(1.2, abs=0.01)
    with pytest.raises(TutorError, match="follows the drone"):
        t.play_score("tempo", speed=2)
    wait_end(t)
    times = [when for when, on, _ in log.notes if on]
    assert len(times) == 4
    cycle = 0.3 * 4
    assert ((times[0] - started) / cycle) % 1 == pytest.approx(0, abs=0.05) or ((times[0] - started) / cycle) % 1 == pytest.approx(1, abs=0.05)
    assert [round(b - a, 2) for a, b in zip(times, times[1:])] == [pytest.approx(0.3, abs=0.04)] * 3


def test_saved_scores_play_by_name_and_play_along_takes_them(setup, tmp_path):
    t, fake, log = setup
    t.scores = S.Store(tmp_path / "scores")
    out = t.play_score("save", name="Major Minor Neutral", score=EXERCISE)
    assert out["saved"] == "mine/major-minor-neutral" and (tmp_path / "scores" / "major-minor-neutral.json").exists()
    listed = t.play_score("list")["scores"]
    assert listed[0]["id"] == "mine/major-minor-neutral" and listed[0]["title"] == "major, minor, neutral"
    assert t.play_score("show", name="major minor neutral")["score"]["form"] == ["major", "minor", "neutral"]
    started = t.play_score(id="mine/major-minor-neutral", section="minor", output="keys")
    assert started["bars"] == "2" and started["id"] == "mine/major-minor-neutral"
    wait_end(t)
    # play_along judges the player against it: the same notes in time
    piece = t._piece("mine/major-minor-neutral")
    notes, rows, left = playalong.plan(piece["score"], "both", lambda n: 240.0, lambda s: s, lambda p: True)
    assert len(rows) == 3 and [n.pitch for n in notes[:4]] == [124, 134, 142, 152] and not left
    assert t.play_score("delete", name="major minor neutral") == {"deleted": True}
    with pytest.raises(TutorError, match="no piece 'mine/major-minor-neutral'"):
        t.play_score(id="mine/major-minor-neutral")
    with pytest.raises(TutorError, match="save needs a name"):
        t.play_score("save", score=EXERCISE)


def test_one_owner_of_the_lights_at_a_time(setup):
    t, fake, log = setup
    t.play_score(score={"tempo_bpm": 60, "rh": [{"note": "C4", "beats": 8}]}, output="keys")
    time.sleep(0.4)
    with pytest.raises(TutorError, match="a score is playing"):
        t.demo([{"note": "E4"}])
    assert not t._activity.locked()                                  # the refusal did not keep the lock
    out = t.set_lights([{"note": "G4", "color": "blue"}])
    assert out["by_the"] == "score" and out["yours"] == {"blue": ["G4"]}
    assert t.play_score("colors", voice_colors={"rh": "green"})["colours"].startswith("right hand green")
    time.sleep(0.1)
    assert {colour_name(rgb) for rgb in fake.overlay_state.values()} == {"green"}
    t.play_score("stop")
    assert t.set_lights()["lit"] == {"blue": ["G4"]}
    # with sound only it lights nothing, so a demo may run beside it
    t.set_lights(clear="all")
    t.play_score(score={"tempo_bpm": 60, "rh": [{"note": "C4", "beats": 8}]}, output="sound")
    t.demo([{"note": "E4", "beats": 1}], tempo_bpm=240)


# --- pressure after the stroke ---

def test_pressure_shapes():
    assert S.pressure_points("swell", 2) == [(0.0, 0), (1.0, 114)]
    assert S.pressure_points({"shape": "light", "depth": 0.5}, 1) == [(0.0, 0), (0.1, 64), (1.0, 64)]
    assert S.pressure_points("hold", 1) == [(0.0, 89), (1.0, 89)]
    wave = S.pressure_points({"shape": "wave", "rate": 2}, 1)        # two waves in one beat
    values = [v for _, v in wave]
    assert values[0] == 0 and max(values) == 102 and values[len(values) // 4] == 102 and values[len(values) // 2] == 0
    own = S.pressure_points([[0.5, 100], [1, 20]], 2)                # beats after the stroke, of a two-beat note
    assert own == [(0.0, 100), (0.25, 100), (0.5, 20), (1.0, 20)]
    assert S.pressure_at([(0.0, 0), (1.0, 100)], 0.25) == 25
    for bad, words in [("squeeze", "must be one of"), ({"shape": "full", "depth": 2}, "depth"),
                       ({"shape": "wave", "rate": 20}, "rate"), ([[0, 200]], "0..127"), ([1, 2], "points")]:
        with pytest.raises(S.ScoreError, match=words):
            S.pressure_points(bad, 1)


def sent_pressure(fake, address):
    return [p["value"] for batch in fake.replayed for p in batch.get("pressure", []) if (p["board"], p["key"]) == address]


def test_a_note_is_pressed_after_its_stroke_as_the_score_says(setup):
    t, fake, log = setup
    t.play_score(score={"tempo_bpm": 120, "rh": [{"note": "C4", "beats": 2, "pressure": "swell"},
                                                  {"note": "E4", "beats": 2, "pressure": {"shape": "wave", "rate": 1}},
                                                  {"note": "G4", "beats": 1}]}, output="sound")
    wait_end(t)
    struck = [a for _, on, _ in log.notes for a, _, _ in on]
    c4, e4, g4 = struck
    swell = sent_pressure(fake, c4)
    assert len(swell) >= 10 and swell == sorted(swell) and swell[-1] >= 100      # pressed more and more
    wave = sent_pressure(fake, e4)
    top = wave.index(max(wave))
    assert max(wave) >= 95 and 0 < top < len(wave) - 1 and wave[-1] < max(wave) - 40 and wave[0] < 30     # up and down twice
    assert sent_pressure(fake, g4) == []                                          # no shape: no pressure
    # the call's own shape for every note without one; as key presses only nothing is pressed
    fake.replayed.clear()
    out = t.play_score(score={"tempo_bpm": 240, "rh": [{"note": "C4", "beats": 2}]}, output="sound", pressure="full")
    assert "pressure" in out
    wait_end(t)
    assert max(sent_pressure(fake, c4)) == 127
    fake.replayed.clear()
    t.play_score(score={"tempo_bpm": 240, "rh": [{"note": "C4", "beats": 2, "pressure": "full"}]}, output="keys")
    wait_end(t)
    assert fake.replayed == []
    with pytest.raises(TutorError, match="pressure must be one of"):
        t.play_score(score={"rh": [{"note": "C4", "pressure": "squeeze"}]})


# --- the player against the score ---

from tutor import expression  # noqa: E402

SWELL = {"tempo_bpm": 120, "rh": [{"note": n, "beats": 1, **extra} for n, extra in [
    ("C4", {"dynamic": "p"}), ("D4", {}), ("E4", {}), ("F4", {"hairpin": "crescendo"}), ("G4", {}), ("A4", {}), ("B4", {}),
    ("C5", {"dynamic": "f"}), ("B4", {}), ("A4", {}), ("G4", {})]]}


def test_dynamics_are_judged_within_the_players_own_strokes():
    piece = S.compile_score(SWELL, T31, rgb_of)
    beats = [(b["n"], beat, "upper") for b in piece["score"] for beat, _, _ in b["staves"]["upper"]]
    as_marked = [40, 42, 41, 45, 55, 65, 75, 95, 96, 94, 95]      # soft, growing, loud: much softer than the marks' values
    out = expression.judge_dynamics(piece, [(n, beat, staff, v) for (n, beat, staff), v in zip(beats, as_marked)])
    assert "grew as written" in out["crescendo_diminuendo"][0] and "a clear difference" in out["levels"][0]
    assert out["summary"] == "2 of 2 as marked"
    flat = expression.judge_dynamics(piece, [(n, beat, staff, 70) for n, beat, staff in beats])
    assert "stayed about level" in flat["crescendo_diminuendo"][0] and "no difference to hear" in flat["levels"][0]
    assert flat["summary"].startswith("0 of 2")
    assert expression.judge_dynamics(S.compile_score({"rh": [{"note": "C4"}, {"note": "D4"}, {"note": "E4"}]}, T31, rgb_of),
                                     [(1, 0.0, "upper", 50)]) is None          # no marks: nothing to say


class Along(threading.Thread):
    """Plays along with a running score: each of its notes, `late` seconds after the score shows
    it, with velocity from `strength(i)`; `skip`: note numbers left out."""

    def __init__(self, t, fake, late=0.0, strength=lambda i: 80, skip=()):
        super().__init__(daemon=True)
        self.t, self.fake, self.late, self.strength, self.skip = t, fake, late, strength, set(skip)

    def run(self):
        run = self.t._playing[0]
        for i, it in enumerate(run.plan.items):
            when = run.clock.wall(it.t) + self.late
            time.sleep(max(0.0, when - time.monotonic()))
            if i in self.skip:
                continue
            k = it.sound_key
            self.fake.press(k.board, k.key, self.strength(i))
            time.sleep(min(0.2, it.dur * 0.7))
            self.fake.release(k.board, k.key)




def test_check_compares_the_player_with_the_running_score(setup):
    t, fake, log = setup
    t.player.offset_ms = 0.0                                            # as calibrated
    t.play_score(score=SWELL, output="keys")
    Along(t, fake, late=0.01, strength=lambda i: [40, 42, 41, 45, 55, 65, 75, 95, 96, 94, 95][i], skip={9}).start()
    wait_end(t)
    time.sleep(0.5)
    out = t.play_score("check")
    assert out["checked"] == "pass 1, bars 1-3"
    assert out["notes"]["written"] == 11 and out["notes"]["right"] == 10 and out["notes"]["missing"] == 1
    assert any("missing" in w for w in out["notes"]["where"])
    assert "timing" in out and out["dynamics"]["summary"] == "2 of 2 as marked"
    # late against the score: said so
    t.play_score(score=SWELL, output="keys")
    Along(t, fake, late=0.18, strength=lambda i: 70).start()
    wait_end(t)
    time.sleep(0.5)
    late = t.play_score("check")
    assert late["notes"]["right"] == 11 and late["sits"].startswith("late by about") and late["by_bar"]["2"].startswith("late")
    assert "click" not in str(late) and late["tempo_played"] == "kept the score's tempo"
    assert late["dynamics"]["summary"].startswith("0 of 2")


# --- a slide, a vibrato, the brightness of one note ---

def test_bend_vibrato_and_brightness_shapes():
    c4 = T31.parse("C4")[0]
    assert S.bend_points(2, c4, 2, T31) == [(0.0, 0.0), (1.0, 2.0)]
    assert S.bend_points({"to": "D4", "from": 1, "over": 0.5}, c4, 2, T31) == [(0.0, 0.0), (0.5, 0.0), (0.75, 5.0), (1.0, 5.0)]
    assert S.bend_points([[1, -3]], c4, 2, T31) == [(0.0, 0.0), (0.5, -3.0), (1.0, -3.0)]
    assert S.vibrato_of(True, 2) == (15.0, 5.0, 0.125) and S.vibrato_of({"cents": 30, "rate": 6, "after": 1}, 2) == (30.0, 6.0, 0.5)
    assert S.brightness_points(0.8, 1) == [(0.0, 0.8), (1.0, 0.8)]
    assert S.brightness_points("swell", 1)[-1][1] == pytest.approx(114 / 127)
    assert S.value_at([(0.0, 0.0), (1.0, 4.0)], 0.25) == 1.0
    for bad, fn, words in [({"to": "C6"}, lambda x: S.bend_points(x, c4, 1, T31), "an octave"),
                           ({"from": 1}, lambda x: S.bend_points(x, c4, 1, T31), "to"),
                           ({"cents": 500}, lambda x: S.vibrato_of(x, 1), "cents"),
                           (2, lambda x: S.brightness_points(x, 1), "0 \\(dull\\)")]:
        with pytest.raises(S.ScoreError, match=words):
            fn(bad)
    with pytest.raises(S.ScoreError, match="event 1: bend"):
        S.compile_score({"rh": [{"note": "C4", "bend": {"to": "C7"}}]}, T31, rgb_of)


def test_one_voice_slides_and_brightens_on_its_own(setup):
    t, fake, log = setup
    t.piano = Sender("127.0.0.1", 9)
    out = t.play_score(score={"tempo_bpm": 120, "rh": [
        {"note": "C4", "beats": 2, "bend": {"to": "D4", "from": 0.5, "over": 1}},
        {"note": "E4", "beats": 2, "vibrato": {"cents": 20, "rate": 6, "after": 0}, "brightness": "swell"},
        {"note": "G4", "beats": 1}]}, output="sound")
    assert out["expression_per_note"] == "slides and vibrato and brightness on 2 notes, each on its own voice of the piano"
    wait_end(t)
    kb = t.keyboard
    c4, e4, g4 = (kb.keys_for_pitch(kb.tuning.parse(n)[0], near=kb.centre())[0] for n in ("C4", "E4", "G4"))
    msgs = [m for m in t.piano.sent if m[0] == "/piano/voice"]
    slide = [m[3] for m in msgs if tuple(m[1:3]) == c4.midi]
    assert slide[0] == 0.0 and slide == sorted(slide) and slide[-1] == pytest.approx(5 * 12 / 31, abs=0.01)   # up to D4: five steps
    assert all(m[4] == -1.0 for m in msgs if tuple(m[1:3]) == c4.midi)                                       # its brightness is left alone
    vib = [m[3] for m in msgs if tuple(m[1:3]) == e4.midi]
    assert max(vib) == pytest.approx(0.2, abs=0.03) and min(vib) == pytest.approx(-0.2, abs=0.03)             # 20 cents up and down
    bright = [m[4] for m in msgs if tuple(m[1:3]) == e4.midi]
    assert bright[0] < 0.1 and bright[-1] > 0.8 and bright == sorted(bright)
    assert not any(tuple(m[1:3]) == g4.midi for m in msgs)                                                    # a plain note: nothing sent
    # without the piano's address it says so instead of failing in silence
    t.piano = None
    out = t.play_score(score={"tempo_bpm": 240, "rh": [{"note": "C4", "beats": 1, "vibrato": True}]}, output="sound")
    assert "cannot be heard here" in out["not_heard"]


# --- a score that waits for the player (21 Dec: "when I'm finished with the major, it should switch over to the neutral") ---

FIGURES = {
    "title": "major to neutral, at my own pace", "tempo_bpm": 60, "meter": "4/4",
    "sections": {
        "maj": {"rh": [{"note": "C4", "beats": 0.5}, {"note": "E4", "beats": 0.5}, {"note": "G4", "beats": 0.5}, {"note": "B4", "beats": 0.5}],
                "lh": [{"note": "C3", "beats": 2}]},
        "neu": {"rh": [{"note": "C4", "beats": 0.5}, {"note": "vE4", "beats": 0.5}, {"note": "G4", "beats": 0.5}, {"note": "vB4", "beats": 0.5}],
                "lh": [{"note": "C3", "beats": 2}]},
    },
    "form": ["maj", "neu"],
}


def play_note(t, fake, name):
    key = t.keyboard.keys_for_pitch(T31.parse(name)[0])[0]
    fake.press(key.board, key.key)
    time.sleep(0.03)
    fake.release(key.board, key.key)
    time.sleep(0.03)


def lit_names(t, fake):
    kb = t.keyboard
    return sorted({kb.at_address(b, k).name for (b, k) in fake.overlay_state})


def wait_for(cond, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def test_each_bar_stays_lit_until_the_player_has_played_it(setup):
    t, fake, log = setup
    rules = {"C": "orange", "E": "yellow", "vE": "yellow", "G": "blue", "B": "magenta", "vB": "magenta"}
    out = t.play_score(score=FIGURES, advance="player", repeat=2, colors=rules)
    assert out["playing"] == "started" and "seconds" not in out and "nothing sounds" in out["advance"]
    assert out["output"] == {"right hand": "keys", "left hand": "keys"}
    assert wait_for(lambda: lit_names(t, fake) == ["B4", "C3", "C4", "E4", "G4"])
    time.sleep(1.2)                                                     # no clock: it waits
    assert lit_names(t, fake) == ["B4", "C3", "C4", "E4", "G4"]
    for n in ("C3", "C4", "E4", "D4", "G4"):                            # both hands at the start in any order; D4 is extra
        play_note(t, fake, n)
    st = t.play_score("status")
    assert st["at"]["bar"] == 1 and st["at"]["next"] == "B4" and st["at"]["played"] == "4 of 5 notes of the bar"
    with pytest.raises(TutorError, match="no tempo"):
        t.play_score("tempo", speed=0.5)
    play_note(t, fake, "B4")
    assert wait_for(lambda: lit_names(t, fake) == ["C3", "C4", "G4", "vB4", "vE4"])
    assert {colour_name(rgb) for rgb in fake.overlay_state.values()} == {"orange", "yellow", "blue", "magenta"}
    for n in ("vB4", "C4", "C3", "vE4", "G4", "vB4"):                   # the vB4 before its turn does not count
        play_note(t, fake, n)
    assert wait_for(lambda: t.play_score("status")["at"].get("pass") == 2)
    assert t.play_score("status")["at"]["played"] == "0 of 5 notes of the bar"
    assert wait_for(lambda: lit_names(t, fake) == ["B4", "C3", "C4", "E4", "G4"])
    for n in ("C4", "C3", "E4", "G4", "B4", "C3", "C4", "vE4", "G4"):
        play_note(t, fake, n)
    assert fake.brightened == 0 and all(hold for _, state, hold in log.overlays[1:])      # no flicker between the bars
    play_note(t, fake, "vB4")
    wait_end(t)
    assert not any(on for _, on, _ in log.notes)                        # nothing sounded
    assert fake.overlay_state == {}                                     # the lights given back at the end
    rep = t.play_score("check")
    assert rep["checked"] == "4 bars finished, 2 full rounds"
    assert [(r["bar"], r["times_played"], r["extra_notes"]) for r in rep["by_bar"]] == [(1, 2, 1), (2, 2, 1)]


def test_all_notes_in_any_order_and_jump(setup):
    t, fake, log = setup
    t.play_score(score=FIGURES, advance="player", done_when="all_notes", repeat=0)
    assert wait_for(lambda: "E4" in lit_names(t, fake))
    t.play_score("jump", bar=2)
    assert wait_for(lambda: "vE4" in lit_names(t, fake))
    for n in ("vB4", "G4", "vE4", "C3", "C4"):
        play_note(t, fake, n)
    assert wait_for(lambda: "E4" in lit_names(t, fake))                 # round and round: bar 1 again
    t.play_score("pause")
    assert wait_for(lambda: fake.overlay_state == {})
    t.play_score("resume")
    assert wait_for(lambda: "E4" in lit_names(t, fake))
    assert t.play_score("stop") == {"playing": "stopped"}
    with pytest.raises(TutorError, match="done_when"):
        t.play_score(score=FIGURES, advance="player", done_when="whenever")
    with pytest.raises(TutorError, match="advance"):
        t.play_score(score=FIGURES, advance="soon")
