#!/usr/bin/env python3
"""Draws the banner and project cards in the style of darkice.cc.

Text is converted to outlines, because GitHub doesn't load web fonts in images.
Requires ImageMagick, `pip install fonttools brotli uharfbuzz`, and the Homepage
repository with its node_modules next to this one.
"""
import base64
import io
import math
import subprocess
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

ASSETS = Path(__file__).parent
HOMEPAGE = ASSETS.parent.parent / "Homepage"
FONTS = HOMEPAGE / "node_modules/@fontsource-variable"

SKY, INK, HAZE, TANK = "#b3d0e6", "#0c1018", "#aebccb", "#dbe025"
DUSK = "#1c4a85"  # The top of the sky in the hero photo.

WIDTH, HEIGHT, MARGIN = 410, 290, 22


def load(path, **axes):
    font = TTFont(FONTS / path)
    font.flavor = None
    data = io.BytesIO()
    font.save(data)
    loaded = hb.Font(hb.Face(data.getvalue()))
    loaded.set_variations(axes)
    return loaded


DISPLAY = load("anybody/files/anybody-latin-standard-normal.woff2", wdth=125, wght=750)
NAME = load("anybody/files/anybody-latin-standard-normal.woff2", wdth=120, wght=800)
BODY = load("archivo/files/archivo-latin-wght-normal.woff2", wght=500)
LABEL = load("archivo/files/archivo-latin-wght-normal.woff2", wght=600)
LETTER = load("archivo/files/archivo-latin-wght-normal.woff2", wght=800)


def text(font, content, size, x, y, fill, tracking=0.0, center=False):
    buffer = hb.Buffer()
    buffer.add_str(content)
    buffer.guess_segment_properties()
    hb.shape(font, buffer)
    scale = size / font.face.upem
    advance = sum(p.x_advance * scale + tracking * size for p in buffer.glyph_positions)
    if center:
        x -= advance / 2
    pen = SVGPathPen(None, lambda value: f"{value:.2f}".rstrip("0").rstrip("."))
    for info, position in zip(buffer.glyph_infos, buffer.glyph_positions):
        font.draw_glyph_with_pen(
            info.codepoint,
            TransformPen(pen, (scale, 0, 0, -scale, x + position.x_offset * scale, y)),
        )
        x += position.x_advance * scale + tracking * size
    return f'<path fill="{fill}" d="{pen.getCommands()}"/>'


def card(name, title, lines, background, color, muted, style, art, logo=""):
    label = " ".join(lines)
    left = MARGIN + (39 if logo else 0)
    body = "".join(
        text(BODY, line, 16.5, MARGIN, 242 + 22 * i, muted) for i, line in enumerate(lines)
    )
    (ASSETS / f"{name}.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
        f'viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-label="{title}: {label}">'
        f"<style>{style}@media(prefers-reduced-motion:reduce)"
        "{*{animation-play-state:paused!important}}</style>"
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{background}"/>'
        f"{art}{logo}{text(DISPLAY, title, 30, left, 212, color, -0.02)}{body}</svg>\n"
    )


def motonav():
    """MotoNav's curve picker: the same trip, curvier each time."""
    left, right, middle = MARGIN + 14, WIDTH - MARGIN - 14, 92

    # The same meanders as RouteLines.astro on the homepage.
    def meander(swing, bends):
        steps = bends * 40
        points = [(0.0, 0.0)]
        for i in range(steps):
            progress = i / steps
            uneven = 0.84 + 0.16 * math.cos(progress * 17 + bends)
            heading = swing * uneven * math.cos(progress * bends * math.pi)
            x, y = points[i]
            points.append((x + math.cos(heading), y - math.sin(heading)))
        end_x, end_y = points[-1]
        scale = (right - left) / end_x
        return "M" + "L".join(
            f"{left + x * scale:.1f} {middle + (y - end_y * x / end_x) * scale:.1f}"
            for x, y in points[::2]
        )

    routes = [(0.62, 3), (1.25, 5), (1.95, 9)]
    # Starts on the finished curvy route, which is also what reduced motion shows.
    art = f'<path class="direct" d="M{left} {middle}H{right}"/>' + "".join(
        f'<path class="route" style="animation-delay:{(i * 4 - 6) % -12}s" '
        f'pathLength="1" d="{meander(*route)}"/>'
        for i, route in enumerate(routes)
    )
    for letter, x in (("A", left), ("B", right)):
        art += f'<circle cx="{x}" cy="{middle}" r="14" fill="{INK}"/>'
        art += text(LETTER, letter, 15, x, middle + 5.2, TANK, center=True)
    style = (
        f"path{{stroke-linecap:round;stroke-linejoin:round}}"
        f".direct{{fill:none;stroke:{INK};stroke-width:2.5;stroke-dasharray:1 8}}"
        f".route{{fill:none;stroke:{INK};stroke-width:6;stroke-dasharray:1 2;"
        "animation:ride 12s ease-out infinite}"
        "@keyframes ride{0%{stroke-dashoffset:1;opacity:1}12%{stroke-dashoffset:0}"
        "31%{stroke-dashoffset:0;opacity:1}33.3%,to{stroke-dashoffset:0;opacity:0}}"
    )
    logo = (
        f'<path transform="translate({MARGIN - 1.7} 183.5) scale(1.17)" fill="{INK}" '
        'd="M7.5 6h6l-7 18h-6zM23.5 6h6l-7 18h-6z"/>'
    )
    card(
        "motonav",
        "MotoNav",
        ["Plans motorcycle rides and round trips", "across Germany, as curvy as you like."],
        TANK, INK, INK, style, art, logo,
    )


def picoled():
    """PicoLED's "Fading snakes" pattern with its "Moving rainbow" color.

    Both depend only on time plus position, so every LED plays one animation,
    offset by one frame from the LED before it.
    """
    columns, rows, snake, padding, delay = 20, 5, 30, 20, 0.04
    length = columns * rows  # A multiple of snake + padding, so the loop is seamless.
    step = (WIDTH - 2 * MARGIN) / columns
    top, led = 34, 9

    def rgba(frame, lit=True):
        position = frame % (snake + padding)
        alpha = (snake - position) / (snake + 1) if lit and position < snake else 0
        state, rest = divmod(frame % length * 765 // length, 255)
        rgb = [0, 0, 0]
        rgb[state % 3], rgb[(state + 1) % 3] = 255 - rest, rest
        brightest = max(rgb)
        return "rgb({} {} {}/{:.2f})".format(*(c * 255 // brightest for c in rgb), alpha)

    frames = {}
    for start in range(0, length, snake + padding):
        for frame in (*range(start, start + snake, 4), start + snake):
            frames[frame] = rgba(frame)
        head = start + snake + padding
        frames[head - 0.5] = rgba(head, lit=False)
    frames[length] = rgba(0)
    keyframes = "".join(
        f"{frame / length * 100:g}%{{color:{color}}}" for frame, color in frames.items()
    )

    centers = []
    for i in range(length):
        row, column = divmod(i, columns)
        # The strip is folded, so every second row runs right to left.
        column = columns - 1 - column if row % 2 else column
        centers.append((MARGIN + step * (column + 0.5), top + step * (row + 0.5)))
    strip = "L".join(f"{x:.1f} {y:.1f}" for x, y in centers)
    leds = "".join(
        f'<use href="#off" x="{x:.1f}" y="{y:.1f}"/>' for x, y in centers
    ) + "".join(
        f'<use href="#on" x="{x:.1f}" y="{y:.1f}" style="animation-delay:{-i * delay:.2f}s"/>'
        for i, (x, y) in enumerate(centers)
    )
    square = f'x="{-led / 2}" y="{-led / 2}" width="{led}" height="{led}"'
    art = (
        f'<defs><rect id="off" {square} fill="#3a4352"/><g id="on" fill="currentColor">'
        f'<circle r="15" opacity=".1"/><circle r="10.5" opacity=".2"/><rect {square}/></g></defs>'
        f'<path fill="none" stroke="#222a38" stroke-width="15" stroke-linejoin="round" '
        f'stroke-linecap="round" d="M{strip}"/>{leds}'
    )
    style = (
        f'use[style]{{animation:snakes {length * delay:g}s linear infinite}}'
        f"@keyframes snakes{{{keyframes}}}"
    )
    card(
        "picoled",
        "PicoLED",
        ["Turns a Raspberry Pi Pico W and an LED strip", "into a light show you control over Wi-Fi."],
        "#121824", "#fff", HAZE, style, art,
    )


def lansync():
    """Each device gets a new file, and both end up with the same folder."""
    page = "M-8-10H3L8-5V10H-8z"

    def file(x, y, kind="", scale=1.0):
        fill = TANK if kind else INK
        # The class goes on the inner path, so animating it keeps the position.
        return (
            f'<g transform="translate({x} {y}) scale({scale})"><path class="{kind}" d="{page}" '
            f'fill="{fill}" stroke="{INK}" stroke-width="2.5" stroke-linejoin="round"/></g>'
        )

    laptop = [(67, 54), (107, 54), (67, 88), (107, 88)]
    phone = [(339, 60), (365, 60), (339, 94), (365, 94)]
    art = (
        f'<g fill="none" stroke="{INK}" stroke-width="5" stroke-linecap="round" '
        'stroke-linejoin="round"><rect x="37" y="30" width="100" height="82" rx="5"/>'
        '<path d="M25 128H149"/><rect x="318" y="26" width="68" height="104" rx="9"/>'
        '<path d="M346 118H358" stroke-width="3.5"/>'
        '<path d="M166 60H302M166 94H302" stroke-width="2.5" stroke-dasharray="1 8"/></g>'
    )
    kinds = ["", "", "first", "second"]
    for (x, y), kind in zip(laptop, kinds):
        art += file(x, y, {"first": "early", "second": "synced"}.get(kind, ""))
    for (x, y), kind in zip(phone, kinds):
        art += file(x, y, {"first": "sent", "second": "late"}.get(kind, ""), 0.85)
    art += file(166, 60, "right") + file(302, 94, "left")

    def appear(name, start):
        return (
            f".{name}{{animation:{name} 8s -3s infinite}}@keyframes {name}"
            f"{{0%,{start}%{{opacity:0;transform:scale(.4)}}{start + 3}%,95%{{opacity:1;"
            f"transform:none}}to{{opacity:0}}}}"
        )

    def travel(name, start, distance):
        return (
            f".{name}{{animation:{name} 8s -3s ease-in-out infinite}}@keyframes {name}"
            f"{{0%,{start}%{{opacity:0;transform:none}}{start + 3}%{{opacity:1;transform:none}}"
            f"{start + 23}%{{opacity:1;transform:translateX({distance}px)}}"
            f"{start + 26}%,to{{opacity:0;transform:translateX({distance}px)}}}}"
        )

    style = (
        appear("early", 3) + travel("right", 8, 136) + appear("sent", 32)
        + appear("late", 42) + travel("left", 47, -136) + appear("synced", 71)
    )
    card(
        "lansync",
        "LANSync",
        ["Keeps a folder in sync between Linux and", "Android on your own network, encrypted."],
        SKY, INK, INK, style, art,
    )


def picoweather():
    """A chart recorder with one line for each thing the sensors measure."""
    left, right = 136, WIDTH - MARGIN
    period = right - left
    lines = [
        ("Temperature", [(1, 6, 0.4), (3, 1.4, 2.0)], 44),
        ("Humidity", [(1, 5, 3.4), (4, 1.8, 0.3)], 44),
        ("Pressure", [(1, 4, 1.7), (2, 3, 0.2)], 60),
        ("CO₂", [(2, 5, 0.9), (5, 2, 1.1)], 30),
        ("VOC", [(3, 4, 2.2), (7, 2.4, 0.5)], 30),
    ]
    art = (
        '<defs><linearGradient id="fade"><stop stop-color="#000"/>'
        '<stop offset=".35" stop-color="#fff"/></linearGradient>'
        f'<mask id="window" maskUnits="userSpaceOnUse" x="{left}" y="0" width="{period}" '
        f'height="170"><rect x="{left}" width="{period}" height="170" fill="url(#fade)"/>'
        "</mask></defs>"
    )
    traces = ""
    for i, (label, waves, seconds) in enumerate(lines):
        y = 38 + 27 * i
        if label == "CO₂":  # The subscript isn't in the font.
            art += text(LABEL, "CO", 15, MARGIN, y + 5, "#fff")
            art += text(LABEL, "2", 10, MARGIN + 22.5, y + 8, "#fff")
        else:
            art += text(LABEL, label, 15, MARGIN, y + 5, "#fff")
        points = "L".join(
            f"{left + x} "
            f"{y + sum(a * math.sin(n * x / period * math.tau + p) for n, a, p in waves):.1f}"
            for x in range(0, 2 * period + 1, 3)
        )
        traces += f'<path style="animation-duration:{seconds}s" d="M{points}"/>'
    art += (
        f'<g mask="url(#window)" fill="none" stroke="{TANK}" stroke-width="3" '
        f'stroke-linejoin="round">{traces}</g>'
    )
    style = (
        "g path{animation:scroll linear infinite}"
        f"@keyframes scroll{{to{{transform:translateX(-{period}px)}}}}"
    )
    card(
        "picoweather",
        "PicoWeather",
        ["Touchscreen weather station that also", "tracks indoor air quality."],
        DUSK, "#fff", "#d6e4f1", style, art,
    )


def banner():
    """The homepage hero, cropped wide, with the name behind the helmet."""
    size, top, height = 3001, 300, 1290

    def embed(path, kind):
        data = base64.b64encode((HOMEPAGE / "src/images" / path).read_bytes()).decode()
        return f'href="data:image/{kind};base64,{data}"'

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1648" '
        f'height="{1648 * height / size:.0f}" viewBox="0 {top} {size} {height}" preserveAspectRatio="xMidYMid slice">'
        '<defs><linearGradient id="sky" x2="0" y2="1"><stop stop-color="#184280" '
        'stop-opacity=".6"/><stop offset=".5" stop-color="#184280" stop-opacity=".4"/>'
        '<stop offset="1" stop-color="#184280" stop-opacity="0"/></linearGradient></defs>'
        f'<image width="{size}" height="3000" {embed("avatar.jpg", "jpeg")}/>'
        f'<rect y="{top}" width="{size}" height="900" fill="url(#sky)"/>'
        f'{text(NAME, "DarkIce", 540, 105, 830, "#fff", -0.03)}'
        f'<image x="1380" y="520" width="660" height="600" {embed("rider-cutout.png", "png")}/>'
        "</svg>"
    )
    subprocess.run(
        ["magick", "svg:-", "-strip", "-quality", "86", ASSETS / "banner.jpg"],
        input=svg.encode(), check=True,
    )


if __name__ == "__main__":
    banner()
    motonav()
    picoled()
    lansync()
    picoweather()
