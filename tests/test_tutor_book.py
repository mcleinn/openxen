"""The teaching book in the library: every figure as printed, found by figure and page, played as written."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "host"))
from tutor import library as lib  # noqa: E402
from tutor import library_build as build  # noqa: E402
from tutor.sample import sample_setup  # noqa: E402
from tutor.session import Tutor, TutorError  # noqa: E402
from tutor.xt import FakeXentool  # noqa: E402


def note(step, name, **k):
    return {"step": step, "name": name, **k}


# a made-up figure in the book data's format (reference/jazz_piano_book/data/README.txt): a pickup, then a
# melody over root-3rd-7th voicings, with a note tied over the beat
FIGURE = {
    "figure": "Figure 3-1", "order": 42, "page": 26, "book_page": 17, "chapter": {"number": 3, "title": "Three-Note Voicings"},
    "title": "A tune, first two bars, with three-note voicings", "kind": "tune_excerpt",
    "shows": "root in the left hand, 3rd and 7th in the right hand, under the melody", "trains": "hearing voicings under a melody",
    "practise": "", "key": "F major", "hands": "both", "tune": "A Tune", "tuning": 12, "status": "checked note by note",
    "chords": [{"bar": 2, "beat": 1, "symbol": "E-7"}, {"bar": 2, "beat": 3, "symbol": "A7"}],
    "bars": [
        {"n": 1, "time": "1/4", "staves": {"upper": [{"beat": 1.0, "dur": 0.5, "notes": [note(53, "F4")]},
                                                     {"beat": 1.5, "dur": 0.5, "notes": [note(55, "G4", finger=2)]}],
                                           "lower": [{"beat": 1.0, "dur": 1.0, "rest": True}]}},
        {"n": 2, "time": "4/4", "staves": {
            "upper": [{"beat": 1.0, "dur": 1.0, "notes": [note(57, "A4")]}, {"beat": 1.0, "dur": 2.0, "notes": [note(43, "G3"), note(50, "D4")]},
                      {"beat": 2.0, "dur": 1.0, "notes": [note(57, "A4", tied=True)]},
                      {"beat": 3.0, "dur": 2.0, "notes": [note(55, "G4")]}, {"beat": 3.0, "dur": 2.0, "notes": [note(43, "G3"), note(49, "C#4")]}],
            "lower": [{"beat": 1.0, "dur": 2.0, "notes": [note(28, "E2")]}, {"beat": 3.0, "dur": 2.0, "notes": [note(33, "A2")]}]}},
    ],
}


def make_book(folder: Path) -> None:
    folder.mkdir(parents=True)
    (folder / "fig_3_1.json").write_text(json.dumps(FIGURE), encoding="utf-8")
    (folder / "index.json").write_text(json.dumps([{"figure": "Figure 3-1", "file": "fig_3_1.json"}]), encoding="utf-8")
    (folder / "outline.json").write_text(json.dumps({"chapters": [{"number": 3, "title": "Three-Note Voicings",
                                                                   "teaches": "root, 3rd and 7th", "able_to": "voice a lead sheet"}]}), encoding="utf-8")
    (folder / "concepts.json").write_text(json.dumps([{"id": "c1", "page": 26, "statement": "The 3rd and 7th tell the chord."}]), encoding="utf-8")


def test_the_book_is_found_by_figure_and_page_and_played_as_written(tmp_path):
    make_book(tmp_path / "book")
    counts = build.build(tmp_path / "nothing", tmp_path / "lib", tmp_path / "book")
    assert counts == {"book": 1}
    fake = FakeXentool(sample_setup(31, (0, 1, 2, 3, 4)))
    t = Tutor(fake, library=lib.Library(tmp_path / "lib"))
    try:
        assert "Jazz Piano Book" in t.library("overview")["pieces"]["book"]["what"]
        for text in ("page 17", "figure 3-1", "3-1", "Fig. 3.1"):
            assert [f["id"] for f in t.library("search", text=text)["figures"]] == ["book/3-1"], text
        assert t.library("search", text="page 30")["matches"] == 0
        got = t.library("get", id="book/3-1")
        assert got["page"] == 17 and got["chapter"]["number"] == 3 and got["chords"].startswith("bar 2 beat 1: E-7")
        assert got["the_book_says_on_this_page"] == ["The 3rd and 7th tell the chord."] and "never as block chords" in got["how"]
        bar2 = got["as_printed"][1]
        assert bar2["chords"] == "E-7 (beat 1) A7 (beat 3)"
        assert [(n["hand"], n["beat"], n["notes"]) for n in bar2["notes"]][:4] == [
            ("right", 1.0, "A4"), ("right", 1.0, "G3 D4"), ("left", 1.0, "E2"), ("right", 2.0, "A4 held on (tied)")]
        assert got["as_printed"][0]["notes"][1]["notes"] == "G4 (finger 2)"
        assert [n["hand"] for n in t.library("get", id="book/3-1", part="lower")["as_printed"][1]["notes"]] == ["left", "left"]
        # played as written, on the nearest notes, without asking for them: the tied A4 is struck once and held
        sent = []
        notes = fake.notes

        def logged(on=None, off=None):
            sent.extend(on or [])
            notes(on=on, off=off)
        fake.notes = logged
        out = t.play_score(id="book/3-1", tempo_bpm=240)
        assert out["playing"] == "started" and "printed note names" in out["approximated"] and out["notes"] == 10
        t._playing[0].join(10)
        assert len(sent) == 10
        a4 = t.keyboard.keys_for_pitch(4 * 31 + 23)[0]
        held = [ms for (addr, _, ms) in sent if addr == (a4.board, a4.key)]
        assert len(held) == 1 and held[0] >= 0.45 * 1000          # two beats at 240 per minute, less a little for legato
        # each note on its printed name (C#4, not Db4: different keys in 31); alter changes chosen notes by their place in the chord
        kb = t.keyboard

        def played(**kw):
            sent.clear()
            out = t.play_score(id="book/3-1", tempo_bpm=400, **kw)
            t._playing[0].join(10)
            return out, [kb.at_address(*addr).name for addr, _, _ in sent]
        out, names = played()
        assert "C#4" in names and "Db4" not in names and "as printed" in out["spelling"]
        out, names = played(alter={"dominant_seventh": "harmonic"})
        assert out["altered"] == {"the seventh of dominant chords as the harmonic seventh (7/4)": "2 notes"}
        assert names.count("vG3") == 1 and "vG4" in names and "G4" in names        # the G of A7 (also the melody's), not the pickup's
        out, names = played(alter={"third": "neutral"})
        assert {"^G3", "^C4"} <= set(names) and "C#4" not in names
        out, names = played(alter={"A4": "vA4"})
        assert names.count("vA4") == 1 and out["altered"] == {"A4 as vA4": "1 note"}
        with pytest.raises(TutorError, match="alter by role"):
            t.play_score(id="book/3-1", alter={"third": "blue"})
    finally:
        t.stop()
        t.pump.stop()
