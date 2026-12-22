"""The legend of the lit colours: one row per colour that is lit, saying what it means, for a
panel on the call page (`GET /lights`, server.py) that the player sees while the lights are on.

The meaning is pre-filled from what is lit and the tuning: the root (the key lit in the root
colour, else the lowest lit note) by its name, every other colour as its interval above the
root with its size in steps ("minor third, +8"), marked when a piano has no such interval.
Colours with a fixed job say it ("comes next", "right", "wrong", the fingers). The teacher can
give any colour a label of its own (set_lights `labels`); it replaces the pre-filled one until
the teacher changes or removes it."""
from __future__ import annotations

Rgb = tuple[int, int, int]
TWELVE = ("C", "Db", "D", "Eb", "E", "F", "F#", "Gb", "G", "Ab", "A", "Bb", "B")    # the piano's intervals above C
DEGREES = {2: "second", 3: "third", 6: "sixth", 7: "seventh"}                      # those that come minor and major


def hex_of(rgb: Rgb) -> str:
    return "#%02X%02X%02X" % tuple(rgb)


def interval_name(t, steps: int) -> str:
    """A plain name of an interval above the root: "minor third", "neutral third" (between
    minor and major), "harmonic seventh" (7/4, when the tuning has it apart), else the
    tuning's own name."""
    steps %= t.edo
    if steps == 0:
        return "root"
    harm = t.steps_for(7 / 4)
    minor7 = (t.parse("Bb")[0] - t.parse("C")[0]) % t.edo
    if steps == harm and harm != minor7:
        return "harmonic seventh"
    for n, word in DEGREES.items():
        low = {2: "Db", 3: "Eb", 6: "Ab", 7: "Bb"}[n]
        high = {2: "D", 3: "E", 6: "A", 7: "B"}[n]
        lo, hi = ((t.parse(x)[0] - t.parse("C")[0]) % t.edo for x in (low, high))
        if lo < steps < hi:
            return f"neutral {word}"
    return t.words(t.interval(steps))


def piano_steps(t) -> set[int]:
    return {(t.parse(n)[0] - t.parse("C")[0]) % t.edo for n in TWELVE} | {0}


def build(kb, lit: dict, root_rgbs: set, fixed: dict, labels: dict) -> list[dict]:
    """Rows for what is lit. `lit`: key id -> (address, rgb); `root_rgbs`: colours that mean
    the root; `fixed`: rgb -> a fixed job; `labels`: rgb -> the teacher's own label."""
    t = kb.tuning
    groups: dict[Rgb, list] = {}
    for kid, (_, rgb) in lit.items():
        key = kb.keys.get(kid)
        if key is not None:
            groups.setdefault(tuple(rgb), []).append(key)
    if not groups:
        return []
    roots = [k for rgb, keys in groups.items() if rgb in root_rgbs for k in keys]
    plain = [k for rgb, keys in groups.items() if rgb not in fixed for k in keys]
    ref = min(roots or plain or [k for keys in groups.values() for k in keys], key=lambda k: k.pitch)
    piano = piano_steps(t)
    rows = []
    for rgb, keys in groups.items():
        row = {"color": hex_of(rgb), "keys": len(keys)}
        steps = sorted({(k.pitch - ref.pitch) % t.edo for k in keys})
        if rgb in labels:
            row["meaning"], row["by"] = labels[rgb], "teacher"
        elif rgb in fixed:
            row["meaning"], row["by"] = fixed[rgb], "job"
        else:
            parts = []
            for s in steps[:3]:
                if s == 0:
                    parts.append(f"{'root' if roots else 'lowest note'}: {t.name(ref.pitch).rstrip('0123456789-')}")
                else:
                    parts.append(f"{interval_name(t, s)} (+{s})" + ("" if s in piano else ", only on this keyboard"))
            if len(steps) > 3:
                parts.append(f"and {len(steps) - 3} more")
            row["meaning"], row["by"] = "; ".join(parts), "theory"
        row["_order"] = (0 if rgb in root_rgbs or steps == [0] else 2 if rgb in fixed else 1, steps[0] if steps else 0)
        rows.append(row)
    rows.sort(key=lambda r: r.pop("_order"))
    return rows
