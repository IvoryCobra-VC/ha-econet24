"""Schedule text helpers shared by the text entity."""
from __future__ import annotations


def schedule_to_text(days: list[list[int]] | None) -> str:
    """7x48 half-hour slot lists -> 'HH:MM-HH:MM,...' when every day matches, else 'custom'."""
    if not days or any(d != days[0] for d in days):
        return "custom"
    out, start = [], None
    for i, on in enumerate(list(days[0]) + [0]):
        if on and start is None:
            start = i
        elif not on and start is not None:
            out.append(f"{start // 2:02d}:{start % 2 * 30:02d}-{i // 2:02d}:{i % 2 * 30:02d}")
            start = None
    return ",".join(out) or "none"


def text_to_schedule(text: str) -> list[list[int]]:
    """'02:00-05:00[,..]' -> 7x48 slot lists (same every day). Raises ValueError."""
    slots = [0] * 48
    text = text.strip()
    if text.lower() not in ("", "none"):
        for part in text.split(","):
            a, b = part.strip().split("-")

            def idx(t: str) -> int:
                h, m = (int(x) for x in t.strip().split(":"))
                if m not in (0, 30) or not 0 <= h <= 24 or (h == 24 and m):
                    raise ValueError("times must be on the hour or half hour")
                return h * 2 + m // 30

            s, e = idx(a), idx(b)
            if e <= s:
                raise ValueError("a window must not cross midnight; split it into two")
            for i in range(s, e):
                slots[i] = 1
    return [list(slots) for _ in range(7)]
