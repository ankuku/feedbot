"""Zero-dependency pure-Python PNG & Unicode chart generator (stdlib only)."""

from __future__ import annotations

import struct
import zlib
from typing import Iterable

# Compact 3x5 pixel bitmap font for digits, uppercase letters, and punctuation.
_FONT_3X5: dict[str, tuple[int, ...]] = {
    "0": (0b111, 0b101, 0b101, 0b101, 0b111),
    "1": (0b010, 0b110, 0b010, 0b010, 0b111),
    "2": (0b111, 0b001, 0b111, 0b100, 0b111),
    "3": (0b111, 0b001, 0b111, 0b001, 0b111),
    "4": (0b101, 0b101, 0b111, 0b001, 0b001),
    "5": (0b111, 0b100, 0b111, 0b001, 0b111),
    "6": (0b111, 0b100, 0b111, 0b101, 0b111),
    "7": (0b111, 0b001, 0b001, 0b010, 0b010),
    "8": (0b111, 0b101, 0b111, 0b101, 0b111),
    "9": (0b111, 0b101, 0b111, 0b001, 0b111),
    "A": (0b010, 0b101, 0b111, 0b101, 0b101),
    "B": (0b110, 0b101, 0b110, 0b101, 0b110),
    "C": (0b111, 0b100, 0b100, 0b100, 0b111),
    "D": (0b110, 0b101, 0b101, 0b101, 0b110),
    "E": (0b111, 0b100, 0b110, 0b100, 0b111),
    "F": (0b111, 0b100, 0b110, 0b100, 0b100),
    "G": (0b111, 0b100, 0b101, 0b101, 0b111),
    "H": (0b101, 0b101, 0b111, 0b101, 0b101),
    "I": (0b111, 0b010, 0b010, 0b010, 0b111),
    "K": (0b101, 0b101, 0b110, 0b101, 0b101),
    "L": (0b100, 0b100, 0b100, 0b100, 0b111),
    "M": (0b101, 0b111, 0b111, 0b101, 0b101),
    "N": (0b101, 0b111, 0b111, 0b111, 0b101),
    "O": (0b111, 0b101, 0b101, 0b101, 0b111),
    "P": (0b111, 0b101, 0b111, 0b100, 0b100),
    "R": (0b110, 0b101, 0b110, 0b101, 0b101),
    "S": (0b111, 0b100, 0b111, 0b001, 0b111),
    "T": (0b111, 0b010, 0b010, 0b010, 0b010),
    "U": (0b101, 0b101, 0b101, 0b101, 0b111),
    "V": (0b101, 0b101, 0b101, 0b101, 0b010),
    "W": (0b101, 0b101, 0b111, 0b111, 0b101),
    "Y": (0b101, 0b101, 0b010, 0b010, 0b010),
    "-": (0b000, 0b000, 0b111, 0b000, 0b000),
    "/": (0b001, 0b001, 0b010, 0b100, 0b100),
    ":": (0b000, 0b010, 0b000, 0b010, 0b000),
    "(": (0b010, 0b100, 0b100, 0b100, 0b010),
    ")": (0b010, 0b001, 0b001, 0b001, 0b010),
    ".": (0b000, 0b000, 0b000, 0b000, 0b010),
    " ": (0b000, 0b000, 0b000, 0b000, 0b000),
}

_BG = (18, 24, 38)
_GRID = (40, 50, 72)
_AXIS = (110, 125, 155)
_BAR = (56, 189, 248)
_AVG_LINE = (251, 191, 36)
_TEXT = (226, 232, 240)
_MUTED = (148, 163, 184)


class _Canvas:
    """Minimal RGB pixel buffer that encodes directly to PNG."""

    def __init__(self, width: int, height: int, bg: tuple[int, int, int]) -> None:
        self.width = width
        self.height = height
        self.buf = bytearray(bg * (width * height))

    def set_px(self, x: int, y: int, color: tuple[int, int, int]) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            idx = (y * self.width + x) * 3
            self.buf[idx : idx + 3] = bytes(color)

    def fill_rect(
        self, x0: int, y0: int, x1: int, y1: int, color: tuple[int, int, int]
    ) -> None:
        cx0 = max(0, x0)
        cy0 = max(0, y0)
        cx1 = min(self.width, x1)
        cy1 = min(self.height, y1)
        if cx0 >= cx1 or cy0 >= cy1:
            return
        row_bytes = bytes(color) * (cx1 - cx0)
        stride = self.width * 3
        for y in range(cy0, cy1):
            start = y * stride + cx0 * 3
            self.buf[start : start + len(row_bytes)] = row_bytes

    def draw_text(
        self,
        x: int,
        y: int,
        text: str,
        color: tuple[int, int, int],
        scale: int = 2,
    ) -> None:
        cursor = x
        for ch in text.upper():
            glyph = _FONT_3X5.get(ch, _FONT_3X5[" "])
            for row_i, bits in enumerate(glyph):
                for col_i in range(3):
                    if bits & (1 << (2 - col_i)):
                        self.fill_rect(
                            cursor + col_i * scale,
                            y + row_i * scale,
                            cursor + (col_i + 1) * scale,
                            y + (row_i + 1) * scale,
                            color,
                        )
            cursor += 4 * scale

    def to_png(self) -> bytes:
        stride = self.width * 3
        raw = bytearray()
        for y in range(self.height):
            raw.append(0)  # PNG filter type 0 (None)
            start = y * stride
            raw.extend(self.buf[start : start + stride])

        def _chunk(tag: bytes, data: bytes) -> bytes:
            return (
                struct.pack("!I", len(data))
                + tag
                + data
                + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)
            )

        ihdr = struct.pack("!IIBBBBB", self.width, self.height, 8, 2, 0, 0, 0)
        return (
            b"\x89PNG\r\n\x1a\n"
            + _chunk(b"IHDR", ihdr)
            + _chunk(b"IDAT", zlib.compress(bytes(raw), level=6))
            + _chunk(b"IEND", b"")
        )


def render_feed_chart_png(
    days_newest_first: Iterable[dict],
    tz_name: str = "GMT",
) -> bytes:
    """Render a bar chart PNG of daily feed intake (mL) for 7, 14, or 30 days."""
    days = list(reversed(list(days_newest_first)))  # oldest -> newest
    n = max(1, len(days))

    width, height = 760, 380
    left, right, top, bottom = 72, 24, 52, 54
    plot_w = width - left - right
    plot_h = height - top - bottom

    canvas = _Canvas(width, height, _BG)

    values = [float(d["feed_total_ml"]) for d in days]
    max_val = max(values) if values else 0.0
    y_max = max(200, int(((max_val * 1.15) // 100 + 1) * 100))
    avg_val = sum(values) / n if n else 0.0

    # Title & legend
    canvas.draw_text(
        left,
        16,
        f"DAILY FEED ML - LAST {n} DAYS ({tz_name})",
        _TEXT,
        scale=2,
    )
    canvas.draw_text(
        width - 175,
        18,
        f"AVG:{int(round(avg_val))}ML",
        _AVG_LINE,
        scale=2,
    )

    # Horizontal gridlines & Y-axis ticks (0%, 25%, 50%, 75%, 100%)
    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        y = top + int(plot_h * (1.0 - frac))
        line_color = _AXIS if frac == 0.0 else _GRID
        canvas.fill_rect(left, y, width - right, y + 1, line_color)
        tick_val = int(round(y_max * frac))
        canvas.draw_text(10, y - 5, str(tick_val), _MUTED, scale=2)

    # Bars
    slot_w = plot_w / n
    bar_w = max(4, int(slot_w * 0.62))
    label_step = 1 if n <= 10 else (2 if n <= 16 else 5)

    for idx, day in enumerate(days):
        val = float(day["feed_total_ml"])
        x_center = int(left + (idx + 0.5) * slot_w)
        x0 = x_center - bar_w // 2
        x1 = x0 + bar_w
        bar_h = int((val / y_max) * plot_h) if y_max > 0 else 0
        y0 = top + plot_h - bar_h
        y1 = top + plot_h
        if bar_h > 0:
            canvas.fill_rect(x0, y0, x1, y1, _BAR)

        # Value label on top for 7/14-day views
        if n <= 14 and val > 0:
            val_str = str(int(round(val)))
            tx = x_center - (len(val_str) * 4)
            canvas.draw_text(tx, max(top + 2, y0 - 12), val_str, _TEXT, scale=1)

        # X-axis date label (MM/DD)
        if idx % label_step == 0 or idx == n - 1:
            short_date = day["date_label"].split()[-1]
            tx = x_center - (len(short_date) * 4)
            canvas.draw_text(tx, height - bottom + 12, short_date, _MUTED, scale=2)

    # Dashed average line
    if avg_val > 0:
        avg_y = top + int(plot_h * (1.0 - min(1.0, avg_val / y_max)))
        for x in range(left, width - right, 10):
            canvas.fill_rect(x, avg_y, min(x + 6, width - right), avg_y + 2, _AVG_LINE)

    return canvas.to_png()


def render_unicode_chart(days_newest_first: Iterable[dict]) -> str:
    """Render a compact Unicode bar chart string for quick text previews."""
    days = list(reversed(list(days_newest_first)))
    max_val = max((float(d["feed_total_ml"]) for d in days), default=0.0)
    blocks = " ▁▂▃▄▅▆▇█"
    lines = []
    for d in days:
        val = float(d["feed_total_ml"])
        ratio = (val / max_val) if max_val > 0 else 0.0
        filled = int(round(ratio * 8))
        bar = "█" * filled + "░" * (8 - filled)
        if val > 0 and filled == 0:
            bar = blocks[1] + "░" * 7
        lines.append(f"`{d['date_label']}` {bar} *{int(round(val))} mL*")
    return "\n".join(lines)
