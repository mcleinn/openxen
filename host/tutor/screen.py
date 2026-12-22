"""What the player's screen shows next to the teacher's picture, as a live stream of events
(`GET /screen`, server-sent events; server.py): the legend of the lit colours and the interval
contour chart of what is being played.

Nothing here waits for the network: a chart is sent once, whole, when a score, demo or exercise
starts (every note with its time, pitch, hand and colour), and afterwards only what changes,
the moment it changes: the clock (start, tempo, pause, jump: the page runs its own copy of it,
so the playhead moves smoothly), the note being waited for (exercises and scores at the
player's pace), every key the player presses (on the same clock), the legend, and the
teacher's marks and notes on the chart. A page that connects gets the current state first.

Events (JSON, each with "type"):
  legend    {show, rows}                                       (legend.py)
  chart     {id, title, edo, mode: clock|player, length, repeat, notes: [...], bars: [[n, t]]}
            a note: {i, t, d, p, s, c, bar, beat, n, mv, ch}: index, start and length in score
            seconds at the score's own tempo, pitch, staff (upper|lower), colour ("#RRGGBB" or
            null: not lit), bar and beat, name, the move from the note before in its hand
            (short interval name, signed steps), part of a chord (not its hand's main note)
  clock     {pos, rate, paused}       position in score seconds when sent; the page counts on
  at        {i: [...]}                the notes the player is to play next (player's pace)
  press     {p, n, on, pos}           a key pressed or let go; pos = the chart's clock then
  played    {p, n, ok, i, dy, off, pos} a press judged against the chart (by the tutor, who knows
            what it waited for at that moment): ok = right; i = the note it was (ok) or the
            note expected (wrong, null when nothing was expected); dy = steps from that note;
            off = early (-) or late (+) in score seconds (on the clock); pos = clock then
  settings  {view: notes|rhythm, show: auto|show|hide}   (melody and bass: two lines over each other)
  notes     {items: [{at, text, pin}]}  the teacher's short notes, pinned to note indices
  marks     {items: [{from, to}]}     stretches of notes the teacher points at
  chart_end {}                        the score, demo or exercise is over
"""
from __future__ import annotations

import queue
import threading
import time

VIEWS = ("notes", "rhythm")
SHOWS = ("auto", "show", "hide")
MAX_NOTE_CHARS = 60
MAX_NOTES = 3


def short_move(t, steps: int) -> str:
    """The short name of a move between two notes: "P5", "m3", "n3" (neutral), "h7" (the
    harmonic seventh), "P8"; the size in steps is said beside it."""
    from .legend import interval_name
    n = abs(int(steps))
    if n == 0:
        return "P1"
    within = n % t.edo
    if n < t.edo:
        word = interval_name(t, within)
        if word.startswith("neutral "):
            return "n" + {"second": "2", "third": "3", "sixth": "6", "seventh": "7"}[word.split()[1]]
        if word == "harmonic seventh":
            return "h7"
    try:
        return t.interval(n)
    except Exception:
        return f"{n}"


def chart_notes(t, events: list[tuple]) -> tuple[list[dict], dict]:
    """Chart notes from (start, length, pitch, staff, colour, bar, beat, key), in score seconds:
    sorted, numbered, each hand's main note (the highest of the right hand, the lowest of the
    left hand at one moment) with its move from the main note before; the others of a chord
    marked `ch`. Returns the notes and {key: index} (key: the caller's own id of each event)."""
    rows = sorted(events, key=lambda e: (round(e[0], 4), e[3] != "upper", -e[2] if e[3] == "upper" else e[2]))
    out, last_main, main_at, index = [], {}, {}, {}
    for start, length, pitch, staff, colour, bar, beat, ident in rows:
        index[ident] = len(out)
        key = (round(start, 4), staff)
        note = {"i": len(out), "t": round(start, 4), "d": round(length, 4), "p": int(pitch), "s": staff, "c": colour,
                "bar": bar, "beat": round(beat, 3), "n": t.name(pitch)}
        if key in main_at:                      # a chord: the main note of this moment came first
            note["ch"] = True
            note["iv"] = int(pitch) - main_at[key]
        else:
            main_at[key] = int(pitch)
            before = last_main.get(staff)
            if before is not None and before != pitch:
                note["mv"] = [short_move(t, pitch - before), int(pitch - before)]
            last_main[staff] = int(pitch)
        out.append(note)
    return out, index


class Screen:
    """The stream's hub: keeps the current state for pages that connect later and hands every
    event to every page connected now (each reads its own queue)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._subs: list[queue.Queue] = []
        self.legend: dict = {"show": False, "rows": []}
        self.chart: dict | None = None
        self.clock: dict | None = None          # {pos, rate, paused, wall}: wall = monotonic time of pos
        self.at: list[int] | None = None
        self.settings = {"view": "notes", "show": "auto"}
        self.notes: list[dict] = []
        self.marks: list[dict] = []

    # --- subscribers ---

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue()
        with self._lock:
            for ev in self._snapshot():
                q.put(ev)
            self._subs.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)

    def _snapshot(self) -> list[dict]:
        out = [{"type": "settings", **self.settings}, {"type": "legend", **self.legend}]
        if self.chart:
            out.append({"type": "chart", **self.chart})
            if self.clock:
                out.append(self._clock_event())
            if self.at is not None:
                out.append({"type": "at", "i": self.at})
            out.append({"type": "notes", "items": list(self.notes)})
            out.append({"type": "marks", "items": list(self.marks)})
        return out

    def _send(self, ev: dict) -> None:
        ev.setdefault("ts", round(time.monotonic(), 4))
        for q in list(self._subs):
            q.put(ev)

    # --- what the tutor reports ---

    def set_legend(self, legend: dict) -> None:
        with self._lock:
            if legend == self.legend:
                return
            self.legend = legend
            self._send({"type": "legend", **legend})

    def start_chart(self, chart: dict) -> None:
        with self._lock:
            self.chart, self.clock, self.at, self.notes, self.marks = chart, None, None, [], []
            self._send({"type": "chart", **chart})

    def end_chart(self, chart_id: str | None = None) -> None:
        with self._lock:
            if self.chart is None or (chart_id is not None and self.chart.get("id") != chart_id):
                return
            self.chart, self.clock, self.at, self.notes, self.marks = None, None, None, [], []
            self._send({"type": "chart_end"})

    def set_clock(self, pos: float, rate: float, paused: bool, wall: float | None = None) -> None:
        """The chart's clock: score position `pos` at monotonic time `wall` (now if None)."""
        now = time.monotonic()
        wall = now if wall is None else wall
        with self._lock:
            if self.chart is None:
                return
            self.clock = {"pos": pos, "rate": rate, "paused": paused, "wall": wall}
            self._send(self._clock_event(now))

    def _clock_event(self, now: float | None = None) -> dict:
        c = self.clock
        return {"type": "clock", "pos": round(self.position(now), 4), "rate": c["rate"], "paused": c["paused"]}

    def position(self, now: float | None = None) -> float | None:
        """Where the chart's clock is now, in score seconds (None without a clocked chart)."""
        c = self.clock
        if not c:
            return None
        now = time.monotonic() if now is None else now
        if c["paused"]:
            return c["pos"]
        return c["pos"] + (now - c["wall"]) * c["rate"]

    def set_at(self, indices: list[int]) -> None:
        indices = sorted(int(i) for i in indices)
        with self._lock:
            if self.chart is None or indices == self.at:
                return
            self.at = indices
            self._send({"type": "at", "i": indices})

    MATCH_S = 0.3           # on the clock: a press this close (wall seconds) to a note of the same pitch is that note

    def press(self, pitch: int, name: str, on: bool, when: float) -> None:
        with self._lock:
            if not self._subs:
                return
            pos = self.position(when) if self.chart else None
            self._send({"type": "press", "p": pitch, "n": name, "on": on,
                        **({"pos": round(pos, 4)} if pos is not None else {})})
            if on and pos is not None and self.chart and self.chart.get("mode") == "clock":
                self._judge_on_clock(pitch, name, pos)

    def _judge_on_clock(self, pitch: int, name: str, pos: float) -> None:
        """A press while a chart plays on its clock: the note of that pitch nearest in time, if
        close enough, else wrong against the note due then (shown ones first: those are the
        player's part)."""
        c, notes = self.clock, self.chart["notes"]
        length = self.chart.get("length") or 0
        here = pos % length if length > 0 and self.chart.get("repeat") != 1 and pos >= length else pos
        window = self.MATCH_S * max(0.05, c["rate"])
        mine = [n for n in notes if n.get("c")] or notes
        same = [n for n in mine if n["p"] == pitch and abs(n["t"] - here) <= window]
        if same:
            n = min(same, key=lambda n: abs(n["t"] - here))
            self._send({"type": "played", "p": pitch, "n": name, "ok": True, "i": n["i"], "dy": 0,
                        "off": round(here - n["t"], 4), "pos": round(here, 4)})
            return
        due = [n for n in mine if abs(n["t"] - here) <= window] or [n for n in mine if n["t"] <= here + 1e-6][-1:]
        n = min(due, key=lambda n: (abs(n["p"] - pitch), abs(n["t"] - here))) if due else None
        self._send({"type": "played", "p": pitch, "n": name, "ok": False, "i": n["i"] if n else None,
                    "dy": (pitch - n["p"]) if n else None, "pos": round(here, 4)})

    def judged(self, pitch: int, name: str, ok: bool, index: int | None, expected: list[int] | None = None) -> None:
        """A press judged by what waits for the player (a score at their pace, an exercise): right
        (`index` = the note it was) or wrong (against the nearest of the notes `expected`)."""
        with self._lock:
            if self.chart is None:
                return
            notes = self.chart["notes"]
            if ok:
                self._send({"type": "played", "p": pitch, "n": name, "ok": True, "i": index, "dy": 0})
                return
            near = min((notes[i] for i in (expected or []) if i < len(notes)), key=lambda n: abs(n["p"] - pitch), default=None)
            self._send({"type": "played", "p": pitch, "n": name, "ok": False, "i": near["i"] if near else None,
                        "dy": (pitch - near["p"]) if near else None})

    # --- what the teacher sets ---

    def set_settings(self, **kw) -> dict:
        with self._lock:
            for k, v in kw.items():
                if v is not None:
                    self.settings[k] = v
            self._send({"type": "settings", **self.settings})
            return dict(self.settings)

    def add_note(self, at: int, text: str, pin: bool) -> None:
        with self._lock:
            self.notes = [n for n in self.notes if n["at"] != at][-(MAX_NOTES - 1):] + [{"at": at, "text": text, "pin": pin}]
            self._send({"type": "notes", "items": list(self.notes)})

    def add_mark(self, first: int, last: int) -> None:
        with self._lock:
            self.marks = self.marks[-2:] + [{"from": first, "to": last}]
            self._send({"type": "marks", "items": list(self.marks)})

    def clear_marks_and_notes(self) -> None:
        with self._lock:
            self.notes, self.marks = [], []
            self._send({"type": "notes", "items": []})
            self._send({"type": "marks", "items": []})
