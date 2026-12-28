"""Recover lines which the book layout model deferred to the footnotes."""

import re
from itertools import pairwise

_NOTE_MARKER = re.compile(r"^\s*(?:[*†‡]|[(（\[]\s*\d+\s*[]）)]|\d+\s*[-.)ـ])")


def _adjacent(upper, lower):
    """Two consecutive baselines with comparable size in the same column."""
    x0, y0, x1, y1 = upper
    u0, v0, u1, v1 = lower
    width = min(x1 - x0, u1 - u0)
    short, tall = sorted((y1 - y0, v1 - v0))
    if width <= 0 or short <= 0 or short < 0.65 * tall:
        return False
    overlap = min(x1, u1) - max(x0, u0)
    if overlap < 0.55 * width:
        return False
    return v0 - y1 <= 0.75 * short and (v0 + v1 - y0 - y1) / 2 >= 0.55 * short


def restore_inline_notes(page) -> bool:
    """Reinsert misplaced notes into local gaps without sorting across columns or pairs.

    A book export separately collects footnotes even when their indices are in
    reading order. Repair the role as well, keeping the actual line IDs intact.
    """
    from waraqa.book.roles import Role

    lines = page.lines
    order = page.order or list(range(len(lines)))
    notes = [
        i for i in order if lines[i].role in (Role.FOOTNOTE, Role.MARGINALIA) and not _NOTE_MARKER.match(lines[i].text)
    ]
    if not notes:
        return False

    body = {Role.BODY, Role.SHARH}
    flow = body | {Role.HEADING, Role.POETRY}
    positions = {idx: n for n, idx in enumerate(order)}
    by_height = sorted(notes, key=lambda i: (lines[i].box[1] + lines[i].box[3], -lines[i].box[2]))
    moved = set()
    before = {}
    for upper, lower in pairwise(order):
        a, b = lines[upper], lines[lower]
        if a.role not in flow or b.role not in flow or not ({a.role, b.role} & body):
            continue
        if b.box[1] <= a.box[1]:
            continue
        # Follow a continuous stack between two existing lines. An actual footer
        # has no subsequent main-text anchor in the same column.
        stack = []
        last = a.box
        for i in by_height:
            box = lines[i].box
            if i in moved or positions[i] < positions[lower] or box[1] >= b.box[1]:
                continue
            if _adjacent(last, box):
                stack.append(i)
                last = box
        if stack and _adjacent(last, b.box):
            before[lower] = stack
            moved.update(stack)

    if not moved:
        return False
    page.order = []
    for i in order:
        if i in moved:
            continue
        for j in before.get(i, ()):
            lines[j].role = Role.BODY
            lines[j].start = True
            page.order.append(j)
        page.order.append(i)
    return True
