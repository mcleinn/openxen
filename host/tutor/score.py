"""Scores the tutor plays (`play_score`): a composition of the library or a score the teacher
writes, sounded, shown as key presses, or both, on one master clock that can be changed while it
runs (tempo, pause, jump, following the drone).

A teacher's score (JSON) is compiled into the library's own piece format (bars in two staves with
expression marks, see `library_build.py` and `expression.py`), so that everything that plays or
judges a library piece takes it as it is: `Performance` turns its dynamics into loudness, and
`play_along` judges the player against it.

    {"title": "major, minor, neutral", "tempo_bpm": 60, "meter": "4/4",
     "voices": {"rh": {"output": "keys", "color": "orange"}, "lh": {"output": "sound"}},
     "sections": {"A": {"rh": [{"chord": "C4 major7", "beats": 4, "dynamic": "p", "hairpin": "crescendo"},
                               {"notes": ["C4", "Eb4", "G4", "Bb4"], "beats": 4, "dynamic": "f"}],
                        "lh": [{"note": "C3", "beats": 8}]},
                  "B": {...}},
     "form": ["A", "A", "B"]}

A section without "sections" can be given directly ({"rh": [...], "lh": [...]}). An event is
{"note"} | {"notes": [...]} | {"chord": "C4 minor7", "inversion"} | {"rest": true}, with
"beats" (its length in beats of the metre, default 1; 0.5, 1/3 ...), optional "at" (where it
starts, in beats from the start of the section; the next event follows it), "lasts" (how long
it sounds or shows, if shorter or longer than "beats"), "tie" (joins the same notes before),
"color", "velocity", and marks: "dynamic" (ppp .. fff, sf ...), "hairpin" ("crescendo" or
"diminuendo", up to the next event of that voice with a dynamic), "articulation" (accent,
marcato, staccato, staccatissimo, tenuto), "fermata": true, "tempo" ("ritardando",
"accelerando" with "until": beats it lasts).
"""
from __future__ import annotations

import json
import math
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import expression

VOICE_NAMES = {"rh": "upper", "right": "upper", "upper": "upper", "melody": "upper", "treble": "upper",
               "lh": "lower", "left": "lower", "lower": "lower", "bass": "lower"}
OUTPUTS = ("sound", "keys", "both")
DYNAMICS = set(expression.LEVELS) | {"sf", "sfz", "fz", "rf", "fp", "sfp"}
ARTICULATIONS = ("accent", "marcato", "staccato", "staccatissimo", "tenuto")
TEMPO_WORDS = ("ritardando", "rallentando", "ritenuto", "accelerando")
EVENT_KEYS = {"note", "notes", "chord", "inversion", "rest", "beats", "at", "lasts", "tie", "color", "velocity", "label",
              "dynamic", "hairpin", "articulation", "fermata", "tempo", "until", "pressure", "bend", "vibrato", "brightness"}
# Pressure on a sounding key after its stroke (aftertouch), as a shape over the note's length:
# name -> (depth it reaches by default, 0..1; what the hand does)
PRESSURE_SHAPES = {
    "light": (0.35, "pressed lightly after the stroke and kept so"),
    "full": (1.0, "pressed fully down right after the stroke and kept so"),
    "hold": (0.7, "held steadily at one pressure from the stroke on"),
    "swell": (0.9, "pressed more and more over the note"),
    "fade": (0.9, "pressed at first, then let up over the note"),
    "wave": (0.8, "pressed and let up again and again (rate: waves per beat)"),
}
PRESSURE_STEP_S = 0.025     # pressure is sent this often while a note with a shape sounds
LEGATO = 0.95           # a sounding note ends a little before its full length, so repeated notes are heard


class ScoreError(ValueError):
    pass


def pressure_points(spec, beats: float, where: str = "pressure") -> list[tuple[float, int]] | None:
    """A pressure shape -> points (share of the note's length 0..1, value 0..127), joined by
    straight lines. `spec`: a shape name, {"shape", "depth": 0..1, "rate": waves per beat}, or
    the teacher's own points [[beat after the stroke, value 0..127], ...]. `beats`: the note's
    length in beats (for points in beats and for the waves)."""
    if spec is None:
        return None
    if isinstance(spec, list):
        pts = []
        for pt in spec:
            if not isinstance(pt, (list, tuple)) or len(pt) != 2:
                raise ScoreError(f"{where}: points are [beat after the stroke, value 0..127]")
            b, v = _number(pt[0], where), _number(pt[1], where)
            if not 0 <= v <= 127 or b < 0:
                raise ScoreError(f"{where}: a value is 0..127 at a beat from 0 on")
            pts.append((min(1.0, b / beats) if beats > 0 else 0.0, int(round(v))))
        if not pts:
            raise ScoreError(f"{where}: give at least one point")
        pts.sort()
        if pts[0][0] > 0:
            pts.insert(0, (0.0, pts[0][1]))
        if pts[-1][0] < 1:
            pts.append((1.0, pts[-1][1]))
        return pts
    if isinstance(spec, str):
        spec = {"shape": spec}
    if not isinstance(spec, dict) or str(spec.get("shape", "")).strip().lower() not in PRESSURE_SHAPES:
        raise ScoreError(f"{where} must be one of {', '.join(PRESSURE_SHAPES)}, {{\"shape\", \"depth\", \"rate\"}}, "
                         "or points [[beat, value], ...]")
    shape = str(spec["shape"]).strip().lower()
    depth = _number(spec.get("depth", PRESSURE_SHAPES[shape][0]), f"{where}: depth")
    if not 0 < depth <= 1:
        raise ScoreError(f"{where}: depth is a share of full pressure, more than 0 and at most 1")
    v = int(round(127 * depth))
    if shape == "light" or shape == "full":
        return [(0.0, 0), (0.04 if shape == "full" else 0.1, v), (1.0, v)]
    if shape == "hold":
        return [(0.0, v), (1.0, v)]
    if shape == "swell":
        return [(0.0, 0), (1.0, v)]
    if shape == "fade":
        return [(0.0, v), (1.0, 0)]
    rate = _number(spec.get("rate", 1), f"{where}: rate")
    if not 0 < rate <= 8:
        raise ScoreError(f"{where}: rate is waves per beat, more than 0 and at most 8")
    waves = max(0.5, rate * beats)
    n = max(8, int(waves * 8))
    return [(i / n, int(round(v * 0.5 * (1 - math.cos(2 * math.pi * waves * i / n))))) for i in range(n + 1)]


def bend_points(spec, pitch: int, beats: float, tuning, where: str = "bend") -> list[tuple[float, float]] | None:
    """How a note's pitch moves while it sounds, in steps of the tuning from the written note:
    points (share of the note's length, steps). `spec`: a number (steps reached at the end, a
    straight slide from the start), {"to": note, "from": beats after the stroke the slide
    starts, "over": beats it takes}, or points [[beat after the stroke, steps], ...]."""
    if spec is None:
        return None
    share = (lambda b: min(1.0, max(0.0, b / beats)) if beats > 0 else 1.0)
    if isinstance(spec, (int, float)) and not isinstance(spec, bool):
        if abs(spec) > tuning.edo:
            raise ScoreError(f"{where}: at most an octave ({tuning.edo} steps) either way")
        return [(0.0, 0.0), (1.0, float(spec))]
    if isinstance(spec, dict):
        if "to" not in spec:
            raise ScoreError(f"{where}: {{\"to\": a note, \"from\": beats, \"over\": beats}}")
        try:
            target, has_octave = tuning.parse(str(spec["to"]))
        except Exception as e:
            raise ScoreError(f"{where}: '{spec['to']}' is not a note ({e})") from None
        if not has_octave:
            raise ScoreError(f"{where}: the note it slides to needs an octave")
        steps = target - pitch
        if abs(steps) > tuning.edo:
            raise ScoreError(f"{where}: at most an octave either way")
        start = _number(spec.get("from", 0), f"{where}: from")
        over = _number(spec.get("over", max(0.0, beats - start)), f"{where}: over")
        a, b = share(start), share(start + max(0.0, over))
        return [(0.0, 0.0), (a, 0.0), (max(a, b), float(steps)), (1.0, float(steps))]
    if isinstance(spec, list) and spec:
        pts = []
        for pt in spec:
            if not isinstance(pt, (list, tuple)) or len(pt) != 2:
                raise ScoreError(f"{where}: points are [beat after the stroke, steps]")
            v = _number(pt[1], where)
            if abs(v) > tuning.edo:
                raise ScoreError(f"{where}: at most an octave either way")
            pts.append((share(_number(pt[0], where)), v))
        pts.sort()
        if pts[0][0] > 0:
            pts.insert(0, (0.0, 0.0))
        if pts[-1][0] < 1:
            pts.append((1.0, pts[-1][1]))
        return pts
    raise ScoreError(f"{where}: a number of steps, {{\"to\": note}}, or points [[beat, steps], ...]")


def vibrato_of(spec, beats: float, where: str = "vibrato") -> tuple[float, float, float] | None:
    """(cents up and down, waves per second, share of the note before it begins) or None."""
    if spec is None or spec is False:
        return None
    if spec is True:
        spec = {}
    if not isinstance(spec, dict):
        raise ScoreError(f"{where}: true, or {{\"cents\": 20, \"rate\": 5, \"after\": beats}}")
    cents = _number(spec.get("cents", 15), f"{where}: cents")
    rate = _number(spec.get("rate", 5), f"{where}: rate")
    after = _number(spec.get("after", min(0.25, beats / 2)), f"{where}: after")
    if not 0 < cents <= 100 or not 0 < rate <= 12:
        raise ScoreError(f"{where}: cents 1-100 and rate (waves per second) up to 12")
    return cents, rate, min(1.0, after / beats) if beats > 0 else 0.0


def brightness_points(spec, beats: float, where: str = "brightness") -> list[tuple[float, float]] | None:
    """How bright the note sounds over its length, 0..1: a number, a shape name (as for
    pressure), or points [[beat after the stroke, 0..1], ...]."""
    if spec is None:
        return None
    if isinstance(spec, (int, float)) and not isinstance(spec, bool):
        if not 0 <= spec <= 1:
            raise ScoreError(f"{where}: 0 (dull) to 1 (bright)")
        return [(0.0, float(spec)), (1.0, float(spec))]
    if isinstance(spec, list):
        if any(not isinstance(pt, (list, tuple)) or len(pt) != 2 or not 0 <= _number(pt[1], where) <= 1 for pt in spec):
            raise ScoreError(f"{where}: points are [beat after the stroke, 0..1]")
        return [(u, v / 127.0) for u, v in pressure_points([[pt[0], _number(pt[1], where) * 127] for pt in spec], beats, where)]
    return [(u, v / 127.0) for u, v in pressure_points(spec, beats, where)]


def value_at(points, u: float) -> float:
    """A shape of floats at share `u` (straight lines between the points)."""
    if u <= points[0][0]:
        return points[0][1]
    for (a, va), (b, vb) in zip(points, points[1:]):
        if u <= b:
            return va + (vb - va) * (u - a) / (b - a) if b > a else vb
    return points[-1][1]


def pressure_at(points: list[tuple[float, int]], u: float) -> int:
    """The value of a pressure shape at share `u` of the note."""
    if u <= points[0][0]:
        return points[0][1]
    for (a, va), (b, vb) in zip(points, points[1:]):
        if u <= b:
            return int(round(va + (vb - va) * (u - a) / (b - a))) if b > a else vb
    return points[-1][1]


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    if not s:
        raise ScoreError("give the score a name (letters or digits)")
    return s[:60]


# --- a teacher's score -> a piece in the library's format ---

def _meter(text: str) -> tuple[str, float, float]:
    m = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*", str(text or "4/4"))
    if not m or int(m.group(1)) < 1 or int(m.group(2)) not in (1, 2, 4, 8, 16):
        raise ScoreError(f"meter must be like 4/4, 3/4 or 6/8, not '{text}'")
    count, unit = int(m.group(1)), int(m.group(2))
    return f"{count}/{unit}", count * 4.0 / unit, 4.0 / unit       # time signature, quarters per bar, quarters per beat


def _number(value, what: str) -> float:
    if isinstance(value, str) and re.fullmatch(r"\s*\d+\s*/\s*\d+\s*", value):     # "1/3"
        a, b = value.split("/")
        return int(a) / int(b)
    try:
        return float(value)
    except (TypeError, ValueError):
        raise ScoreError(f"{what} must be a number (beats), not '{value}'") from None


def _pitches(ev: dict, tuning, where: str) -> list[int]:
    if ev.get("rest"):
        return []
    names = [ev["note"]] if ev.get("note") else ev.get("notes")
    if names:
        if isinstance(names, str):
            names = [names]
        out = []
        for name in names:
            try:
                pitch, has_octave = tuning.parse(str(name))
            except Exception as e:
                raise ScoreError(f"{where}: '{name}' is not a note of this tuning ({e})") from None
            if not has_octave:
                raise ScoreError(f"{where}: '{name}' needs an octave (for example {str(name).strip()}4)")
            out.append(pitch)
        return out
    if ev.get("chord"):
        parts = str(ev["chord"]).split(maxsplit=1)
        try:
            root, has_octave = tuning.parse(parts[0])
            if not has_octave:
                raise ScoreError(f"{where}: the chord's root '{parts[0]}' needs an octave (for example {parts[0]}4 major)")
            chord = tuning.chord(root, parts[1] if len(parts) > 1 else "major", int(ev.get("inversion") or 0), parts[0])
        except ScoreError:
            raise
        except Exception as e:
            raise ScoreError(f"{where}: chord '{ev['chord']}': {e}") from None
        return list(chord.pitches)
    raise ScoreError(f"{where}: an event needs note, notes, chord or rest")


def compile_score(src: dict, tuning, rgb_of) -> dict:
    """A teacher's score -> a piece as the library holds compositions (`score`: bars with
    `staves` upper and lower of (beat, length, steps), `expression` marks per bar), plus what
    only such a score has: `extra` per note (colour, velocity), `voices` (output and colour per
    staff) and `form_sections` (label, first bar, last bar) for jumping. `rgb_of` turns a colour
    word into RGB (the tutor's own, so the same words work everywhere)."""
    if not isinstance(src, dict):
        raise ScoreError("a score is an object: {\"title\", \"tempo_bpm\", \"meter\", \"sections\" or \"rh\"/\"lh\", \"form\"}")
    time_sig, bar_q, beat_q = _meter(src.get("meter", "4/4"))
    bpm = _number(src.get("tempo_bpm", 80), "tempo_bpm")
    if not 10 <= bpm <= 400:
        raise ScoreError("tempo_bpm must be between 10 and 400 (beats of the metre per minute)")
    bpm_quarters = bpm * beat_q             # the library counts tempo in quarter notes
    if "sections" in src:
        sections = src["sections"]
        if not isinstance(sections, dict) or not sections:
            raise ScoreError("sections must be {name: {voice: [events]}}")
    else:
        own = {k: v for k, v in src.items() if k in VOICE_NAMES or k == "events"}
        if not own:
            raise ScoreError("give sections, or the voices directly (rh, lh: lists of events)")
        sections = {"A": {("rh" if k == "events" else k): v for k, v in own.items()}}
    form = src.get("form") or list(sections)
    if isinstance(form, str):
        form = [form]
    for name in form:
        if name not in sections:
            raise ScoreError(f"form names section '{name}', which is not among the sections ({', '.join(sections)})")
    voices: dict[str, dict] = {}
    for vname, opts in (src.get("voices") or {}).items():
        staff = VOICE_NAMES.get(str(vname).strip().lower())
        if not staff:
            raise ScoreError(f"voice '{vname}': voices are rh (right hand, upper) and lh (left hand, lower)")
        opts = dict(opts or {})
        if opts.get("output") and opts["output"] not in OUTPUTS:
            raise ScoreError(f"voice {vname}: output must be one of {', '.join(OUTPUTS)}")
        if opts.get("color"):
            opts["rgb"] = rgb_of(opts["color"])
        voices[staff] = opts

    notes: list[dict] = []          # q (quarters from the start), dur, pitches, staff, ev
    bars: list[dict] = []
    form_sections: list[tuple[str, int, int]] = []
    q0 = 0.0
    for pass_no, name in enumerate(form):
        sec = sections[name]
        if not isinstance(sec, dict):
            raise ScoreError(f"section {name} must be {{voice: [events]}}")
        length = 0.0
        for vname, events in sec.items():
            if vname == "bars":
                continue
            staff = VOICE_NAMES.get(str(vname).strip().lower())
            if not staff:
                raise ScoreError(f"section {name}: '{vname}' is not a voice (rh or lh)")
            if not isinstance(events, list):
                raise ScoreError(f"section {name}, {vname}: a list of events")
            cursor = 0.0
            for i, ev in enumerate(events):
                where = f"section {name}, {vname}, event {i + 1}"
                if not isinstance(ev, dict):
                    raise ScoreError(f"{where}: an event is an object such as {{\"note\": \"C4\", \"beats\": 1}}")
                unknown = set(ev) - EVENT_KEYS
                if unknown:
                    raise ScoreError(f"{where}: unknown {', '.join(sorted(unknown))}; an event knows {', '.join(sorted(EVENT_KEYS))}")
                beats = _number(ev.get("beats", 1), f"{where}: beats")
                if beats <= 0:
                    raise ScoreError(f"{where}: beats must be more than 0")
                start = _number(ev["at"], f"{where}: at") * beat_q if "at" in ev else cursor
                if start < 0:
                    raise ScoreError(f"{where}: at must not be negative")
                cursor = start + beats * beat_q
                lasts = _number(ev.get("lasts", beats), f"{where}: lasts") * beat_q
                if lasts <= 0:
                    raise ScoreError(f"{where}: lasts must be more than 0")
                pitches = _pitches(ev, tuning, where)
                for word, allowed in (("dynamic", DYNAMICS), ("hairpin", ("crescendo", "diminuendo")),
                                      ("articulation", ARTICULATIONS), ("tempo", TEMPO_WORDS + ("a tempo",))):
                    if ev.get(word) and str(ev[word]).strip().lower() not in allowed:
                        raise ScoreError(f"{where}: {word} must be one of {', '.join(sorted(allowed))}")
                rgb = rgb_of(ev["color"]) if ev.get("color") else None
                velocity = None
                if ev.get("velocity") is not None:
                    velocity = int(_number(ev["velocity"], f"{where}: velocity"))
                    if not 1 <= velocity <= 127:
                        raise ScoreError(f"{where}: velocity must be 1 to 127")
                prev = next((n for n in reversed(notes) if n["staff"] == staff and n["pitches"]), None)
                if ev.get("tie") and prev and sorted(prev["pitches"]) == sorted(pitches) and abs(prev["q"] + prev["dur"] - (q0 + start)) < 1e-6:
                    if prev.get("pressure"):        # the shape stretches over the whole tied note
                        prev["pressure"] = pressure_points(prev["ev"]["pressure"], (prev["dur"] + lasts) / beat_q, f"{where}: pressure")
                    prev["dur"] += lasts
                    length = max(length, cursor)
                    continue
                pressure = pressure_points(ev["pressure"], lasts / beat_q, f"{where}: pressure") if ev.get("pressure") is not None else None
                for word, check in (("bend", lambda: [bend_points(ev["bend"], p, lasts / beat_q, tuning, f"{where}: bend") for p in pitches]),
                                    ("vibrato", lambda: vibrato_of(ev["vibrato"], lasts / beat_q, f"{where}: vibrato")),
                                    ("brightness", lambda: brightness_points(ev["brightness"], lasts / beat_q, f"{where}: brightness"))):
                    if ev.get(word) is not None:
                        check()                     # checked now; worked out per note when it is planned
                notes.append({"q": q0 + start, "dur": lasts, "pitches": pitches, "staff": staff, "ev": ev, "rgb": rgb,
                              "velocity": velocity, "pressure": pressure, "section": name, "pass": pass_no})
            length = max(length, cursor)
        nbars = int(sec.get("bars") or max(1, math.ceil(length / bar_q - 1e-9)))
        first = len(bars) + 1
        for _ in range(nbars):
            bars.append({"n": len(bars) + 1, "length": bar_q, "time": time_sig, "staves": {"upper": [], "lower": []},
                         "expression": [], "extra": {"upper": [], "lower": []}})
        form_sections.append((str(name), first, len(bars)))
        q0 += nbars * bar_q
    if not any(n["pitches"] for n in notes):
        raise ScoreError("the score has no notes")

    def place(q: float) -> tuple[int, float]:
        """Bar index and beat (quarters) of a moment."""
        i = min(int((q + 1e-9) // bar_q), len(bars) - 1)
        return i, round(q - i * bar_q, 4)

    def bar_beat(q: float) -> list:
        if q >= q0 - 1e-9:
            return [len(bars) + 1, 0]       # the end of the piece
        i, beat = place(q)
        return [bars[i]["n"], beat]

    for k, n in enumerate(notes):
        i, beat = place(n["q"])
        bar, ev, hand = bars[i], n["ev"], "right" if n["staff"] == "upper" else "left"
        if n["pitches"]:
            bar["staves"][n["staff"]].append((beat, round(n["dur"], 4), n["pitches"]))
            bar["extra"][n["staff"]].append({"rgb": n["rgb"], "velocity": n["velocity"], "label": ev.get("label"), "section": n["section"],
                                             "pressure": n["pressure"], "bend": ev.get("bend"), "vibrato": ev.get("vibrato"),
                                             "brightness": ev.get("brightness"), "lasts_beats": n["dur"] / beat_q})
        if ev.get("dynamic"):
            bar["expression"].append({"type": "dynamic", "beat": beat, "hand": hand, "value": str(ev["dynamic"]).strip().lower()})
        if ev.get("hairpin"):
            target = next((m["q"] for m in notes[k + 1:] if m["staff"] == n["staff"] and m["ev"].get("dynamic")), q0)
            bar["expression"].append({"type": str(ev["hairpin"]).strip().lower(), "beat": beat, "hand": hand, "to": bar_beat(target)})
        if ev.get("articulation"):
            bar["expression"].append({"type": "articulation", "beat": beat, "hand": hand, "value": str(ev["articulation"]).strip().lower()})
        if ev.get("fermata"):
            bar["expression"].append({"type": "fermata", "beat": beat, "hand": "both"})
        if ev.get("tempo"):
            word = str(ev["tempo"]).strip().lower()
            mark = {"type": "tempo", "beat": beat, "hand": "both", "value": word, "text": word}
            if ev.get("until") is not None:
                mark["to"] = bar_beat(n["q"] + _number(ev["until"], "until") * beat_q)
            bar["expression"].append(mark)
    for bar in bars:                         # the library keeps each staff in time order
        for staff in ("upper", "lower"):
            order = sorted(range(len(bar["staves"][staff])), key=lambda j: bar["staves"][staff][j][0])
            bar["staves"][staff] = [bar["staves"][staff][j] for j in order]
            bar["extra"][staff] = [bar["extra"][staff][j] for j in order]
    return {"title": str(src.get("title") or "untitled"), "tradition": "composition", "tuning": tuning.edo,
            "tempi": [(1, bpm_quarters)], "score": bars, "voices": voices, "form_sections": form_sections,
            "beat_quarters": beat_q, "source": src}


# --- a piece -> what to play and show, in score seconds ---

@dataclass
class Item:
    t: float                    # score seconds from the start of the chosen bars (at rate 1)
    dur: float                  # score seconds it sounds and shows
    pitch: int
    staff: str
    velocity: int
    sound_key: object           # the one key that sounds it
    light_keys: tuple           # the keys that show it
    rgb: tuple | None           # its own colour, if the score gives one
    bar: int
    beat: float
    label: str | None = None
    pressure: list | None = None    # points (share of its length, value) of the pressure after its stroke
    bend: list | None = None        # points (share of its length, steps) the pitch moves from the written note
    vibrato: tuple | None = None    # (cents, waves per second, share before it starts)
    brightness: list | None = None  # points (share of its length, 0..1)

    @property
    def shaped(self) -> bool:
        """Something changes while it sounds (other than the stroke)."""
        return bool(self.pressure or self.bend or self.vibrato or self.brightness)


@dataclass
class Plan:
    items: list[Item]
    length: float                               # score seconds of the chosen bars
    bars: list[tuple[int, float, float]]        # (bar number, start in score seconds, quarter notes per minute)
    sections: list[tuple[str, int, int]] = field(default_factory=list)
    told: dict = field(default_factory=dict)


def plan(piece: dict, kb, from_bar: int, to_bar: int, part: str, here, shift: int, keys: str, voices_out: dict[str, str],
         pressure=None, alter=None) -> Plan:
    """The notes of bars `from_bar`..`to_bar` as items in score seconds at the piece's own tempo
    (loudness, ritardandi and fermatas as `Performance` reads the marks). `here` carries a step of
    the piece's tuning to the keyboard's, `shift` moves the whole piece; single notes without a
    key go to the nearest octave that has one. `keys`: exact | same_note | all_octaves.
    `pressure`: a shape for every note that has none of its own. `alter(bar, beat, staff, step,
    pitch) -> pitch`: chosen notes changed (play_score alter), before a key is looked for."""
    beat_q = float(piece.get("beat_quarters") or 1.0)
    t = kb.tuning
    bars = piece["score"]
    chosen = bars[from_bar - 1:to_bar]
    perform = expression.Performance(piece)
    tempi = sorted(piece.get("tempi") or [])
    items: list[Item] = []
    rows: list[tuple[int, float, float]] = []
    folded: dict[str, str] = {}
    silent: list[str] = []
    last_key: dict[str, object] = {}
    at = 0.0
    for bar in chosen:
        marked = [bpm for n, bpm in tempi if n <= bar["n"]]
        bpm = marked[-1] if marked else 60.0
        quarter = 60.0 / bpm
        rows.append((bar["n"], at, bpm))
        extra = bar.get("extra") or {}
        for staff, events in bar["staves"].items():
            if part not in (staff, "both"):
                continue
            ex = extra.get(staff) or []
            for j, (beat, dur, steps) in enumerate(events):
                own = ex[j] if j < len(ex) else {}
                start = at + perform.seconds(bar, beat, quarter)
                length = perform.held(bar, beat, dur, staff, quarter)
                velocity = own.get("velocity") or perform.velocity(bar, beat, staff) or (84 if staff == "upper" else 68)
                for step in steps:
                    pitch = here(step) + shift
                    if alter is not None:
                        pitch = alter(bar["n"], float(beat), staff, step, pitch)
                    if not kb.keys_for_pitch(pitch):
                        near = next((pitch + k * t.edo for k in (-1, 1, -2, 2, -3, 3) if kb.keys_for_pitch(pitch + k * t.edo)), None)
                        if near is None:
                            silent.append(t.label(pitch))
                            continue
                        folded[t.label(pitch)] = t.label(near)
                        pitch = near
                    sound = kb.keys_for_pitch(pitch, near=last_key.get(staff) or kb.centre())[0]
                    last_key[staff] = sound
                    if keys == "same_note":
                        shown = tuple(kb.keys_for_pitch(pitch, near=sound))
                    elif keys == "all_octaves":
                        shown = tuple(k for k in kb.keys.values() if k.pitch % t.edo == pitch % t.edo)
                    else:
                        shown = (sound,)
                    shape = own.get("pressure") or (pressure_points(pressure, float(dur) / beat_q) if pressure is not None else None)
                    beats_long = own.get("lasts_beats") or float(dur) / beat_q
                    # a slide "to" a note is measured from the note as written (before moving to fit the
                    # keyboard), so a moved note slides by the same interval
                    bend = bend_points(own["bend"], here(step), beats_long, t) if own.get("bend") is not None else None
                    items.append(Item(round(start, 4), max(0.03, length), pitch, staff, int(velocity), sound, shown,
                                      own.get("rgb"), bar["n"], float(beat), own.get("label"), shape, bend,
                                      vibrato_of(own["vibrato"], beats_long) if own.get("vibrato") is not None else None,
                                      brightness_points(own["brightness"], beats_long) if own.get("brightness") is not None else None))
        at += perform.seconds(bar, bar["length"], quarter)
    told: dict = {}
    if folded:
        told["moved_single_notes"] = (f"{len(folded)} notes outside the keyboard are played an octave or more away: "
                                      + ", ".join(f"{a} as {b}" for a, b in list(folded.items())[:8]) + (" ..." if len(folded) > 8 else ""))
    if silent:
        told["left_out"] = sorted(set(silent))
    if perform.assumed:
        told["expression"] = perform.assumed
    sections = [(name, a, b) for name, a, b in piece.get("form_sections") or [] if b >= from_bar and a <= to_bar]
    items.sort(key=lambda it: (it.t, it.pitch))
    out = Plan(items, at, rows, sections, told)
    out.edo = t.edo
    return out


# --- playing a plan on one master clock ---

class Clock:
    """Score seconds -> wall seconds at a rate (2 = twice the score's tempo), changed while it
    runs without a jump in position: re-anchored where it is."""

    def __init__(self, rate: float, start_wall: float):
        self.rate = rate
        self.anchor_wall = start_wall
        self.anchor_score = 0.0
        self.paused_at: float | None = None
        self.ramp: tuple[float, float, float, float] | None = None     # (from score s, to score s, from rate, to rate)

    def position(self, now: float) -> float:
        if self.paused_at is not None:
            return self.paused_at
        return self.anchor_score + max(0.0, now - self.anchor_wall) * self.rate if now >= self.anchor_wall else self.anchor_score

    def wall(self, score_s: float) -> float:
        return self.anchor_wall + (score_s - self.anchor_score) / self.rate

    def set_rate(self, rate: float, now: float) -> None:
        pos = self.position(now)
        self.anchor_score, self.anchor_wall, self.rate = pos, max(now, self.anchor_wall), rate

    def step_ramp(self, now: float) -> None:
        """During a gradual tempo change: the rate for where the clock is now."""
        if not self.ramp or self.paused_at is not None:
            return
        a, b, r0, r1 = self.ramp
        pos = self.position(now)
        if pos >= b:
            self.set_rate(r1, now)
            self.ramp = None
        else:
            self.set_rate(r0 + (r1 - r0) * max(0.0, pos - a) / (b - a), now)

    def pause(self, now: float) -> None:
        if self.paused_at is None:
            self.paused_at = self.position(now)

    def resume(self, now: float, lead: float = 0.0) -> None:
        if self.paused_at is not None:
            self.anchor_score, self.anchor_wall, self.paused_at = self.paused_at, now + lead, None

    def jump(self, score_s: float, now: float, lead: float = 0.3) -> None:
        self.anchor_score, self.anchor_wall = score_s, now + lead
        if self.paused_at is not None:
            self.paused_at = score_s


class Run(threading.Thread):
    """One score being played: sounds and shows its items on the clock, round and round if
    looping, until stopped. `show(keys -> rgb)` puts lights up, `notes(on, off)` sounds keys."""

    def __init__(self, plan: Plan, clock: Clock, outputs: dict[str, str], colour_of, show, notes, lead: float, repeat: int,
                 on_end=None, press=None, voice=None):
        super().__init__(name="tutor-score", daemon=True)
        self.on_end = on_end            # called when it is over (stopped or at its end), from its thread
        self.press = press              # press([(address, value)]): pressure on sounding keys
        self.voice = voice              # voice([(key, bend in semitones, bright 0..1 or -1)]): one sounding voice of the synth
        self.plan, self.clock, self.outputs = plan, clock, outputs
        self.colour_of, self.show, self.notes = colour_of, show, notes
        self.lead = lead                 # score seconds a note's keys show dimly before it starts
        self.repeat = repeat             # passes through the bars; 0 = until stopped
        self.cond = threading.Condition()
        self.stopped = False
        self.passes_done = 0
        self.log: list[tuple[float, int, str, int, int]] = []      # wall time struck, pitch, staff, pass, item
        self._actions = self._make_actions()
        self._jumped = False
        self._relight = False
        self.error: str | None = None
        self.on_clock = None            # on_clock(clock, now): the clock changed (tempo, pause, jump, a gradual change going on)

    def _tell_clock(self, now: float) -> None:
        if self.on_clock:
            try:
                self.on_clock(self.clock, now)
            except Exception:
                pass

    def _make_actions(self) -> list[tuple[float, int, int]]:
        """(score s, kind, item index); kind 0 = off, 1 = preview, 2 = on: at one moment, ends first."""
        acts = []
        for i, it in enumerate(self.plan.items):
            out = self.outputs.get(it.staff, "sound")
            if out == "none":
                continue
            acts.append((it.t, 2, i))
            acts.append((it.t + it.dur * (LEGATO if out != "keys" else 0.97), 0, i))
            if self.lead > 0 and out in ("keys", "both"):
                acts.append((max(0.0, it.t - self.lead), 1, i))
        acts.sort(key=lambda a: (a[0], a[1]))
        return acts

    # control from other threads
    def control(self, fn, jumped: bool = False, relight: bool = False) -> None:
        """Change the clock (tempo, pause, resume, jump) while it runs. `jumped`: the position
        moved, so what sounds is let go and the score goes on from there. `relight`: the colours
        changed, show what is lit again in them."""
        with self.cond:
            now = time.monotonic()
            fn(self.clock, now)
            self._tell_clock(now)
            if jumped:
                self._jumped = True
            if relight:
                self._relight = True
            self.cond.notify_all()

    def stop(self) -> None:
        with self.cond:
            self.stopped = True
            self.cond.notify_all()

    def where(self, now: float | None = None) -> dict:
        now = time.monotonic() if now is None else now
        pos = self.clock.position(now)
        pass_no = int(pos // self.plan.length) if self.plan.length > 0 else 0
        inside = pos - pass_no * self.plan.length
        row = max((r for r in self.plan.bars if r[1] <= inside + 1e-9), key=lambda r: r[1], default=self.plan.bars[0])
        beat = (inside - row[1]) * row[2] / 60.0
        out = {"bar": row[0], "beat": round(beat + 1, 2), "pass": pass_no + 1}
        sec = next((name for name, a, b in self.plan.sections if a <= row[0] <= b), None)
        if sec:
            out["section"] = sec
        return out

    def run(self) -> None:
        import bisect
        sounding: dict = {}         # address -> item index that owns it
        lit: dict[int, tuple] = {}  # item index -> its keys, while shown
        preview: dict[int, tuple] = {}
        items = self.plan.items
        length = self.plan.length
        times = [a[0] for a in self._actions]
        next_press = 0.0
        next_clock = 0.0            # during a gradual tempo change the screen is told the rate now and then
        sent: dict = {}             # address -> pressure value last sent
        try:
            pass_no, idx = 0, 0
            while True:
                with self.cond:
                    if self.stopped:
                        return
                    now = time.monotonic()
                    self.clock.step_ramp(now)
                    if self.clock.ramp and now >= next_clock:
                        self._tell_clock(now)
                        next_clock = now + 0.2
                    if self._jumped:            # jump, resume: go on exactly from the clock's position
                        self._jumped = False
                        self._release(sounding, lit, preview)
                        pos = self.clock.position(now)
                        pass_no = int(pos // length) if length > 0 else 0
                        idx = bisect.bisect_left(times, pos - pass_no * length - 1e-6)
                    if self._relight:
                        self._relight = False
                        self._light(lit, preview)
                    if self.clock.paused_at is not None:
                        self._release(sounding, lit, preview)
                        self.cond.wait(0.5)
                        continue
                    if self.repeat and pass_no >= self.repeat:
                        return
                    if idx >= len(self._actions):
                        due_wall = self.clock.wall((pass_no + 1) * length)
                    else:
                        due_wall = self.clock.wall(pass_no * length + self._actions[idx][0])
                    pressed = [(addr, i) for addr, i in sounding.items() if (items[i].pressure and self.press)
                               or (self.voice and (items[i].bend or items[i].vibrato or items[i].brightness))]
                    if pressed and now >= next_press:
                        self._press(pressed, pass_no, now, sent)
                        next_press = now + PRESSURE_STEP_S
                    wait = due_wall - now
                    if pressed:
                        wait = min(wait, next_press - now)
                    if self.clock.ramp:
                        wait = min(wait, max(0.0, next_clock - now))
                    if wait > 0.002:
                        self.cond.wait(min(wait, 0.05) if self.clock.ramp else wait)
                        continue
                    if now < due_wall - 0.002:
                        continue
                    if idx >= len(self._actions):     # the pass is over
                        self._release(sounding, lit, preview)
                        pass_no += 1
                        self.passes_done = pass_no
                        idx = 0
                        continue
                    # everything due now, in one go: one change of the lights, one call for the notes
                    changed = False
                    on, off = [], []
                    while idx < len(self._actions) and self.clock.wall(pass_no * length + self._actions[idx][0]) <= now + 0.002:
                        _, kind, i = self._actions[idx]
                        idx += 1
                        it = items[i]
                        out = self.outputs.get(it.staff, "sound")
                        addr = (it.sound_key.board, it.sound_key.key)
                        if kind == 1:
                            preview[i] = it.light_keys
                            changed = True
                        elif kind == 2:
                            preview.pop(i, None)
                            if out in ("sound", "both"):
                                # its length goes with it as a guard (a note is never left hanging); the end is sent too,
                                # so a tempo change while it sounds still ends it in time
                                on.append((addr, it.velocity, max(30, int(it.dur * LEGATO / self.clock.rate * 1000))))
                                sounding[addr] = i
                            if out in ("keys", "both"):
                                lit[i] = it.light_keys
                                changed = True
                            self.log.append((now, it.pitch, it.staff, pass_no, i))
                        else:
                            if sounding.get(addr) == i:
                                off.append(addr)
                                del sounding[addr]
                                sent.pop(addr, None)
                                sent.pop(("v",) + addr, None)
                            if lit.pop(i, None) is not None:
                                changed = True
                    if off or on:
                        try:
                            self.notes(on, off)
                        except Exception:       # a keyboard away for a moment must not end the score
                            pass
                    if changed:
                        self._light(lit, preview)
        except Exception as e:                  # noqa: BLE001 - said in status, not lost in a thread
            self.error = repr(e)
        finally:
            self._release(sounding, lit, preview, final=True)
            if self.on_end:
                try:
                    self.on_end(self)
                except Exception:
                    pass

    def _press(self, pressed: list, pass_no: int, now: float, sent: dict) -> None:
        """What changes while the notes sound, where the clock is in each note: the pressure on
        the keys, and the bend, vibrato and brightness of their voices."""
        pos = self.clock.position(now) - pass_no * self.plan.length
        out, voices = [], []
        edo = getattr(self.plan, "edo", 12)
        for addr, i in pressed:
            it = self.plan.items[i]
            u = max(0.0, min(1.0, (pos - it.t) / it.dur)) if it.dur > 0 else 1.0
            if it.pressure and self.press:
                value = pressure_at(it.pressure, u)
                if sent.get(addr) != value:
                    sent[addr] = value
                    out.append((addr, value))
            if self.voice and (it.bend or it.vibrato or it.brightness):
                semis = value_at(it.bend, u) * 12.0 / edo if it.bend else 0.0
                if it.vibrato and u >= it.vibrato[2]:
                    since = (u - it.vibrato[2]) * it.dur / self.clock.rate        # wall seconds the vibrato has gone on
                    semis += it.vibrato[0] / 100.0 * math.sin(2 * math.pi * it.vibrato[1] * since)
                bright = round(value_at(it.brightness, u), 3) if it.brightness else -1.0
                now_v = (round(semis, 3), bright)
                if sent.get(("v",) + addr) != now_v:
                    sent[("v",) + addr] = now_v
                    voices.append((it.sound_key, now_v[0], now_v[1]))
        if out:
            try:
                self.press(out)
            except Exception:
                pass
        if voices:
            try:
                self.voice(voices)
            except Exception:
                pass

    def _light(self, lit: dict, preview: dict) -> None:
        wanted = {}
        for i, keys in preview.items():
            for k in keys:
                wanted[k] = (70, 70, 70)
        for i, keys in lit.items():
            it = self.plan.items[i]
            rgb = self.colour_of(it)
            for k in keys:
                wanted[k] = rgb
        try:
            self.show(wanted)
        except Exception:
            pass

    def _release(self, sounding: dict, lit: dict, preview: dict, final: bool = False) -> None:
        if sounding:
            try:
                self.notes([], list(sounding))
            except Exception:
                pass
            sounding.clear()
        if lit or preview:
            lit.clear()
            preview.clear()
            if not final:
                self._light(lit, preview)


# --- a score that waits for the player, bar by bar ---

DONE_WHEN = ("sequence", "all_notes")


class Follow(threading.Thread):
    """One score shown bar by bar at the player's own pace: all keys of a bar are lit at once (in
    their colours) and stay lit until the player has played the bar, then the next bar lights up in
    one change of the lights, round and round if looping. Nothing sounds; the player plays.
    `done_when` "sequence": the bar's notes in their order (notes struck together in any order
    among themselves); other notes between them are allowed and counted as extra. "all_notes":
    every note of the bar at least once, in any order. A note counts on any key it is shown on.
    `next_press(timeout)` gives the pitch of the next key pressed, or None."""

    def __init__(self, plan: Plan, outputs: dict[str, str], colour_of, show, next_press, repeat: int, done_when: str = "sequence",
                 label=None, on_end=None):
        super().__init__(name="tutor-score-follow", daemon=True)
        if done_when not in DONE_WHEN:
            raise ScoreError(f"done_when must be one of: {', '.join(DONE_WHEN)}")
        self.plan, self.outputs, self.colour_of, self.show = plan, outputs, colour_of, show
        self.next_press, self.repeat, self.done_when = next_press, repeat, done_when
        self.label = label or str
        self.on_end = on_end
        self.clock = None
        self.cond = threading.Condition()
        self.stopped = False
        self.paused = False
        self.passes_done = 0
        self.error: str | None = None
        self.log: list = []             # kept empty: nothing is struck on a clock
        self.bars_done: list[dict] = []  # {bar, pass, shown, done, extra} (wall times)
        mine = [i for i, it in enumerate(plan.items) if outputs.get(it.staff, "keys") != "none"]
        self.order: list[int] = []      # bar numbers with something to play, in their order
        self.onsets: dict[int, list[list[int]]] = {}   # bar -> item indices struck together, in order
        for n, _, _ in plan.bars:
            its = [i for i in mine if plan.items[i].bar == n]
            if not its:
                continue
            self.order.append(n)
            groups: dict[float, list[int]] = {}
            for i in its:
                groups.setdefault(round(plan.items[i].t, 3), []).append(i)
            self.onsets[n] = [groups[t] for t in sorted(groups)]
        if not self.order:
            raise ScoreError("there is nothing for the player to play in these bars")
        self.ok = {i: {k.pitch for k in plan.items[i].light_keys} for i in mine}
        self._at = 0                    # index into order
        self._pass = 0
        self._goto: int | None = None
        self._relight = False
        self._state = self._fresh()
        self.on_at = None               # on_at(plan item indices): the notes the player is to play next
        self.on_judged = None           # on_judged(pitch, ok, item or None, expected items): each key, right or wrong

    def _judge(self, pitch: int, ok: bool, item, expected: list) -> None:
        if self.on_judged:
            try:
                self.on_judged(pitch, ok, item, expected)
            except Exception:
                pass

    def _tell_at(self) -> None:
        """The notes waited for now: the next of the bar in sequence, else all not yet played."""
        if not self.on_at:
            return
        groups = self.onsets[self.order[self._at]]
        st = self._state
        if self.done_when == "sequence":
            left = [i for i in groups[min(st["onset"], len(groups) - 1)] if i not in st["matched"]] if st["onset"] < len(groups) else []
        else:
            left = [i for g in groups for i in g if i not in st["matched"]]
        try:
            self.on_at(left)
        except Exception:
            pass

    def _fresh(self) -> dict:
        return {"onset": 0, "matched": set(), "extra": 0, "shown": time.monotonic()}

    # control from other threads
    def stop(self) -> None:
        with self.cond:
            self.stopped = True
            self.cond.notify_all()

    def goto(self, bar: int) -> None:
        with self.cond:
            self._goto = self.order.index(bar)

    def relight(self) -> None:
        with self.cond:
            self._relight = True

    def set_paused(self, paused: bool) -> None:
        with self.cond:
            self.paused = paused
            self._relight = True

    def where(self, now: float | None = None) -> dict:
        with self.cond:
            n = self.order[self._at]
            st = self._state
            out = {"bar": n, "pass": self._pass + 1, "waiting": "for the player"}
            notes = [i for g in self.onsets[n] for i in g]
            done = sum(len(g) for g in self.onsets[n][:st["onset"]]) + len(st["matched"]) if self.done_when == "sequence" \
                else len(st["matched"])
            out["played"] = f"{done} of {len(notes)} notes of the bar"
            if self.done_when == "sequence" and st["onset"] < len(self.onsets[n]):
                left = [i for i in self.onsets[n][st["onset"]] if i not in st["matched"]]
                out["next"] = " ".join(self.label(self.plan.items[i].pitch) for i in left)
        sec = next((name for name, a, b in self.plan.sections if a <= n <= b), None)
        if sec:
            out["section"] = sec
        if self.paused:
            out["paused"] = True
        return out

    def _bar_lights(self) -> dict:
        if self.paused:
            return {}
        wanted = {}
        for g in self.onsets[self.order[self._at]]:
            for i in g:
                rgb = self.colour_of(self.plan.items[i])
                for k in self.plan.items[i].light_keys:
                    wanted.setdefault(k, rgb)
        return wanted

    def _light(self) -> None:
        try:
            self.show(self._bar_lights())
        except Exception:
            pass

    def _played(self, pitch: int) -> bool:
        """A key was pressed: True when it finishes the bar."""
        st = self._state
        groups = self.onsets[self.order[self._at]]
        if self.done_when == "all_notes":
            hit = [i for g in groups for i in g if i not in st["matched"] and pitch in self.ok[i]]
            if hit:
                st["matched"].update(i for g in groups for i in g if pitch in self.ok[i])
                self._judge(pitch, True, hit[0], [])
            elif not any(pitch in self.ok[i] for g in groups for i in g):
                st["extra"] += 1
                self._judge(pitch, False, None, [i for g in groups for i in g if i not in st["matched"]])
            return len(st["matched"]) == sum(len(g) for g in groups)
        g = groups[st["onset"]]
        hit = next((i for i in g if i not in st["matched"] and pitch in self.ok[i]), None)
        if hit is None:
            st["extra"] += 1
            self._judge(pitch, False, None, [i for i in g if i not in st["matched"]])
            return False
        self._judge(pitch, True, hit, [])
        st["matched"].add(hit)
        if len(st["matched"]) == len(g):
            st["onset"] += 1
            st["matched"] = set()
        return st["onset"] >= len(groups)

    def run(self) -> None:
        try:
            self._light()
            self._tell_at()
            while True:
                with self.cond:
                    if self.stopped:
                        return
                    if self._goto is not None:
                        self._at, self._goto = self._goto, None
                        self._state = self._fresh()
                        self._relight = True
                        self._tell_at()
                    if self._relight:
                        self._relight = False
                        self._light()
                pitch = self.next_press(0.1)
                if pitch is None:
                    continue
                with self.cond:
                    if self.stopped:
                        return
                    if self.paused:
                        continue
                    if not self._played(pitch):
                        self._tell_at()
                        continue
                    now = time.monotonic()
                    self.bars_done.append({"bar": self.order[self._at], "pass": self._pass, "shown": self._state["shown"],
                                           "done": now, "extra": self._state["extra"]})
                    self._at += 1
                    if self._at >= len(self.order):
                        self._at = 0
                        self._pass += 1
                        self.passes_done = self._pass
                        if self.repeat and self._pass >= self.repeat:
                            self._at = len(self.order) - 1
                            return
                    self._state = self._fresh()
                    self._light()
                    self._tell_at()
        except Exception as e:                  # noqa: BLE001 - said in status, not lost in a thread
            self.error = repr(e)
        finally:
            try:
                self.show({})
            except Exception:
                pass
            if self.on_end:
                try:
                    self.on_end(self)
                except Exception:
                    pass

    def report(self) -> dict:
        """How the player went through the bars: rounds, seconds per bar, extra notes."""
        with self.cond:
            done = list(self.bars_done)
        if not done:
            return {"checked": "nothing yet: the player has not finished a bar"}
        per: dict[int, list[dict]] = {}
        for d in done:
            per.setdefault(d["bar"], []).append(d)
        rows = []
        for n in self.order:
            ds = per.get(n)
            if not ds:
                continue
            secs = [round(d["done"] - d["shown"], 1) for d in ds]
            rows.append({"bar": n, "times_played": len(ds), "seconds": secs[-6:],
                         "extra_notes": sum(d["extra"] for d in ds)})
        out = {"checked": f"{len(done)} bars finished, {self.passes_done} full round{'s' if self.passes_done != 1 else ''}",
               "by_bar": rows,
               "note": "seconds: from a bar lighting up until the player finished it (the first includes getting ready); "
                       "extra notes: notes between the bar's notes that are not in it, or out of turn"}
        return out


# --- saved scores ---

class Store:
    """The teacher's scores by name: JSON files in a folder (`host/tutor/state/scores`, per
    machine), or in memory only."""

    def __init__(self, folder: str | Path | None = None):
        self.folder = Path(folder) if folder else None
        self._mem: dict[str, dict] = {}
        self._lock = threading.Lock()

    def save(self, name: str, score: dict, edo: int) -> str:
        key = slug(name)
        entry = {"name": name, "saved": time.strftime("%Y-%m-%d %H:%M"), "edo": edo, "score": score}
        with self._lock:
            if self.folder:
                self.folder.mkdir(parents=True, exist_ok=True)
                tmp = self.folder / f"{key}.tmp"
                tmp.write_text(json.dumps(entry, ensure_ascii=False, indent=1), encoding="utf-8")
                tmp.replace(self.folder / f"{key}.json")
            else:
                self._mem[key] = entry
        return key

    def get(self, name: str) -> dict | None:
        key = slug(name.split("/", 1)[1] if name.startswith("mine/") else name)
        with self._lock:
            if self.folder:
                p = self.folder / f"{key}.json"
                return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
            return self._mem.get(key)

    def delete(self, name: str) -> bool:
        key = slug(name.split("/", 1)[1] if name.startswith("mine/") else name)
        with self._lock:
            if self.folder:
                p = self.folder / f"{key}.json"
                if p.exists():
                    p.unlink()
                    return True
                return False
            return self._mem.pop(key, None) is not None

    def all(self) -> list[dict]:
        with self._lock:
            if self.folder:
                if not self.folder.exists():
                    return []
                out = []
                for p in sorted(self.folder.glob("*.json")):
                    try:
                        out.append({**json.loads(p.read_text(encoding="utf-8")), "key": p.stem})
                    except ValueError:
                        continue
                return out
            return [{**v, "key": k} for k, v in self._mem.items()]
