"""Render the responsive GitHub Stats figures from year-to-date activity and language totals."""

from calendar import month_abbr, monthrange
from datetime import date
from math import floor, log10
from textwrap import wrap
from unicodedata import east_asian_width
from xml.etree import ElementTree as ET


STYLES = """
  svg { --ink:#1f2933; --muted:#576574; --rule:#d9e0e7; --activity:#578a7a; --peak:#14755a; --repos:#537fa5; --commits:#399279; --partial:#c1dbcf; --rail:#eef2f4; }
  text { fill:var(--ink); font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif; }
  .muted { fill:var(--muted); } .strong { font-weight:650; } .num { font-variant-numeric:tabular-nums; }
  @media (prefers-color-scheme:dark) {
    svg { --ink:#edf1f4; --muted:#a1acb8; --rule:#303b46; --activity:#77ac98; --peak:#7adab4; --repos:#7ca9d1; --commits:#72bca3; --partial:#426b59; --rail:#202a34; }
  }
"""


def element(parent, tag, attributes=None, content=None):
    node = ET.SubElement(parent, tag, {k: str(v) for k, v in (attributes or {}).items()})
    if content is not None:
        node.text = str(content)
    return node


def label(parent, x, y, value, size, style="", anchor="start"):
    return element(parent, "text", {
        "x": round(x, 2), "y": round(y, 2), "font-size": size,
        "class": style, "text-anchor": anchor,
    }, value)


def rule(parent, x, y, right):
    element(parent, "line", {"x1": x, "x2": right, "y1": y, "y2": y, "stroke": "var(--rule)"})


def bar(parent, x, y, width, height, fill, radius):
    return element(parent, "rect", {
        "x": round(x, 2), "y": round(y, 2), "width": round(width, 2), "height": round(height, 2),
        "rx": round(min(radius, width / 2, height / 2), 2), "fill": f"var(--{fill})",
    })


def compact(count):
    for factor, suffix in ((10**9, "B"), (10**6, "M"), (10**3, "k")):
        if count >= factor:
            return f"{count / factor:.1f}".rstrip("0").rstrip(".") + suffix
    return str(count)


def scale(peak):
    if peak <= 2:
        cap = max(peak, 1)
        return cap, range(cap + 1)
    half = peak / 2
    magnitude = 10 ** floor(log10(half))
    multiplier = max(n for n in (1, 1.5, 2, 2.5, 3, 4, 5, 7.5, 10) if n * magnitude <= half)
    step = max(1, round(multiplier * magnitude))
    return peak * 1.04, range(0, peak + 1, step)


def draw_activity(svg, day, months, mobile, width, pad):
    total = sum(m["count"] for m in months)
    active_days = sum(m["active_days"] for m in months)
    last_month = month_abbr[day.month]
    date_span = f"Jan 1 – {last_month} {day.day}, {day.year}" if (day.month, day.day) != (1, 1) else f"Jan 1, {day.year}"
    label(svg, pad, 26, "Contribution activity", 19 if mobile else 21, "strong")
    label(svg, pad if mobile else width-pad, 48 if mobile else 26, date_span, 12, "muted", "start" if mobile else "end")
    summary = f"{total:,}"
    size = min(45, 470 / len(summary)) if mobile else min(55, 285 / len(summary))
    number = label(svg, pad, 100 if mobile else 94, summary, round(size), "strong num")
    number.set("letter-spacing", "-2")
    label(svg, pad, 119, "contribution" if total == 1 else "contributions", 16)
    label(svg, width-pad if mobile else pad, 118 if mobile else 149,
          f"{active_days} active {'day' if active_days == 1 else 'days'}", 12, "muted", "end" if mobile else "start")

    left, right = (pad + 25 if mobile else 228), width - pad
    top, bottom = (148, 220) if mobile else (55, 149)
    counts = [m["count"] for m in months]
    peak = max(counts)
    peak_index = counts.index(peak)
    cap, ticks = scale(peak)
    slot = (right - left) / len(months)
    bar_width = min(slot * .62, 32)
    partial = day.day < monthrange(day.year, day.month)[1]
    partial_text = f"{last_month} 1" if day.day == 1 else f"{last_month} 1–{day.day}"
    for tick in ticks:
        y = bottom - (bottom - top) * tick / cap
        rule(svg, left, y, right)
        label(svg, left-6, y+3, compact(tick), 10, "muted num", "end")

    for i, count in enumerate(counts):
        current = i == len(counts) - 1
        incomplete = current and partial
        x = left + (i + .5) * slot
        height = (bottom - top) * count / cap
        is_peak = i == peak_index and peak != 0
        shade = "partial" if incomplete else "peak" if is_peak else "activity"
        item = element(svg, "g")
        month = month_abbr[i+1]
        element(item, "title", content=f"{partial_text if incomplete else month}: {count:,} contributions")
        bar(item, x - bar_width/2, bottom-height, bar_width, height, shade, 2)
        if is_peak or current:
            label(svg, x, bottom-height-5, compact(count), 11 if mobile else 12, "strong num", "middle")
        if not mobile or len(counts) <= 8 or i % 2 == 0 or current:
            label(svg, x, bottom+17, month + ("*" if incomplete else ""), 10 if mobile else 12, "muted", "middle")
    if partial:
        label(svg, right, bottom+36, f"* {partial_text} only", 11, "muted", "end")


def draw_languages(svg, day, rows, mobile, width, pad):
    divider = 270 if mobile else 198
    rule(svg, pad, divider, width-pad)
    label(svg, pad, divider+31, "Languages", 20, "strong")
    total = sum(row["repositories"] for row in rows)
    noun = "repository" if total == 1 else "repositories"
    label(svg, pad, divider+52, f"{total:,} public, non-fork {noun}", 13, "muted")
    if not rows:
        return divider + 72

    header_y = divider + 78
    repo_x, repo_right, commit_x = (133, 211, 228) if mobile else (225, 438, 477)
    label(svg, pad, header_y, "Primary language", 11 if mobile else 12, "muted")
    label(svg, repo_x, header_y, "Repos", 11 if mobile else 12, "muted")
    label(svg, commit_x, header_y, "Commits", 11 if mobile else 12, "muted")
    repo_max = max(row["repositories"] for row in rows)
    commit_max = max(row["commits"] for row in rows)
    cols = [("repositories", repo_x, repo_right, repo_max, "repos"),
            ("commits", commit_x, width-pad, commit_max, "commits")]
    y = header_y + 21
    size = 12 if mobile else 13
    line_height = size + 3
    for row in rows:
        name = row["name"]
        lines = wrap(name, width=17 if mobile else 26, break_on_hyphens=False) or [name]
        for i, line in enumerate(lines):
            text = label(svg, pad, y+i*line_height, line, size)
            # Cap unusually wide scripts or glyphs within the name column.
            name_space = repo_x - pad - 10
            em = sum(1 if east_asian_width(c) in {"W", "F"} or c in "WM@"
                     else .78 if c.isupper() else .63 for c in line)
            if em * size > name_space:
                text.set("textLength", str(name_space))
                text.set("lengthAdjust", "spacingAndGlyphs")
        for key, left, right, maximum, color in cols:
            count = row[key]
            reserve = max(26 if mobile else 39, len(f"{maximum:,}") * size * .63 + 5)
            track = max(0, right - left - reserve)
            bar(svg, left, y-7, track, 5, "rail", 2.5)
            if count:
                bar(svg, left, y-7, track * count / maximum, 5, color, 2.5)
            label(svg, right, y, f"{count:,}", size, "num", "end")
        y += (24 if mobile else 22) + (len(lines)-1) * line_height

    footer = (f"Commits in {day.year} by the profile owner, on default branches, "
              "grouped by repository primary language.")
    if mobile:
        label(svg, pad, y+15, f"Commits in {day.year} by the profile owner, on default", 11, "muted")
        label(svg, pad, y+30, "branches, grouped by repository primary language.", 11, "muted")
        return y + 41
    label(svg, pad, y+5, footer, 12, "muted")
    return y + 13


def render_stats(login: str, day: date, months: list[dict], languages: list[dict], mobile: bool) -> bytes:
    """Render January through day, requiring a record even for inactive months."""
    by_month = {m["month"]: m for m in months}
    months = [by_month[f"{day.year}-{month:02d}"] for month in range(1, day.month + 1)]
    rows = [
        {**row, "name": "Unclassified" if row["name"] in {"No primary language", "Unclassified"} else row["name"]}
        for row in languages
    ]
    rows.sort(key=lambda row: (row["name"] == "Unclassified", -row["repositories"], -row["commits"], row["name"]))
    width, pad = (336, 14) if mobile else (760, 24)
    svg = ET.Element("svg", {"xmlns": "http://www.w3.org/2000/svg", "width": str(width),
                             "role": "img", "aria-labelledby": "title description"})
    element(svg, "title", {"id": "title"}, f"GitHub Stats for {login}, year to {day.isoformat()}")
    activity = ", ".join(f"{month_abbr[i+1]} {m['count']}" for i, m in enumerate(months))
    distribution = ", ".join(f"{r['name']}: {r['repositories']} repositories, {r['commits']} commits" for r in rows)
    element(svg, "desc", {"id": "description"},
            f"Monthly contributions: {activity}. Public owned non-fork repositories and "
            f"{day.year} default-branch commits by repository primary language: {distribution or 'none'}.")
    element(svg, "style", content=STYLES)
    draw_activity(svg, day, months, mobile, width, pad)
    height = draw_languages(svg, day, rows, mobile, width, pad)
    svg.set("viewBox", f"0 0 {width} {height}")
    svg.set("height", str(height))
    ET.indent(svg)
    return ET.tostring(svg, encoding="utf-8")
