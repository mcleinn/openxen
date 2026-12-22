"""The legend of the lit colours on the player's screen: pre-filled from the tuning, labelled by the teacher."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "host"))
from tutor import legend as legend_mod  # noqa: E402
from tutor.sample import sample_setup  # noqa: E402
from tutor.session import ROLES, Tutor, TutorError  # noqa: E402
from tutor.theory import tuning_for  # noqa: E402
from tutor.xt import FakeXentool  # noqa: E402


@pytest.fixture()
def t():
    tutor = Tutor(FakeXentool(sample_setup(31, (0, 1, 2, 3, 4))))
    yield tutor
    tutor.stop()
    tutor.pump.stop()


def meanings(out):
    return [(r["name"], r["meaning"]) for r in out["rows"]]


def test_interval_names_for_the_legend():
    t = tuning_for(31)
    assert [legend_mod.interval_name(t, s) for s in (8, 9, 10, 18, 25, 26, 27, 28)] == [
        "minor third", "neutral third", "major third", "perfect fifth", "harmonic seventh", "minor seventh",
        "neutral seventh", "major seventh"]
    assert legend_mod.interval_name(tuning_for(12), 10) == "minor seventh"      # no harmonic seventh apart in 12


def test_the_legend_is_pre_filled_from_what_is_lit(t):
    assert t.legend() == {"show": False, "rows": []}
    out = t.set_lights([{"note": "C4", "role": "root", "keys": "exact"}, {"note": "Eb4", "color": "white", "keys": "exact"},
                        {"note": "vE4", "color": "yellow", "keys": "exact"}, {"note": "G4", "color": "green", "keys": "exact"}])
    leg = t.legend()
    assert leg["show"] is True
    assert meanings(leg) == [("orange", "root: C"), ("white", "minor third (+8)"),
                             ("yellow", "neutral third (+9), only on this keyboard"), ("green", "perfect fifth (+18)")]
    assert out["legend"]["yellow"] == "neutral third (+9), only on this keyboard"
    # without a root colour the lowest note is the reference; one colour for several notes names each
    t.set_lights([{"notes": None, "note": "C4", "keys": "exact"}, {"note": "E4", "keys": "exact"}, {"note": "G4", "keys": "exact"}], clear="all")
    assert meanings(t.legend()) == [("white", "lowest note: C; major third (+10); perfect fifth (+18)")]
    t.set_lights(clear="all")
    assert t.legend()["show"] is False


def test_the_teacher_labels_a_colour_in_the_same_call(t):
    lit = []
    restore = t.lights.restore

    def watch(new):                 # what the legend says as soon as the lights have changed
        restore(new)
        lit.append(meanings(t.legend()))
    t.lights.restore = watch
    t.set_lights([{"note": "C4", "role": "root", "keys": "exact"}, {"note": "vE4", "color": "yellow", "keys": "exact"}],
                 labels={"yellow": "the in-between third"})
    assert lit[-1] == [("orange", "root: C"), ("yellow", "the in-between third")]
    assert all(("yellow", "neutral third (+9), only on this keyboard") not in rows for rows in lit)      # never shown first
    row = t.legend()["rows"][1]
    assert row["by"] == "teacher"
    # a colour rule can carry the label; every tool that takes colors takes it
    t.set_lights(colors={"vE": {"color": "cyan", "label": "neither sad nor bright"}})
    t.set_lights([{"note": "vE4", "keys": "exact"}], clear="all")
    assert meanings(t.legend()) == [("cyan", "neither sad nor bright")]
    t.set_lights(labels={"cyan": ""})
    assert meanings(t.legend()) == [("cyan", "lowest note: vE")]
    with pytest.raises(TutorError, match="labels"):
        t.set_lights(labels="everything")


def test_the_legend_can_be_hidden_and_jobs_say_themselves(t):
    t.set_lights([{"note": "C4", "keys": "exact"}], legend="hide")
    assert t.legend()["show"] is False and t.set_lights()["legend"] == "hidden"
    t.set_lights(legend="auto")
    assert t.legend()["show"] is True
    with pytest.raises(TutorError, match="legend"):
        t.set_lights(legend="sometimes")
    kb = t.keyboard
    c4, e4 = kb.keys_for_pitch(4 * 31)[0], kb.keys_for_pitch(4 * 31 + 10)[0]
    lit = {c4.id: ((c4.board, c4.key), ROLES["finger1"]), e4.id: ((e4.board, e4.key), ROLES["next"])}
    rows = legend_mod.build(kb, lit, {ROLES["root"]}, {ROLES["finger1"]: "thumb", ROLES["next"]: "comes next"}, {})
    assert [(r["meaning"], r["by"]) for r in rows] == [("thumb", "job"), ("comes next", "job")]
