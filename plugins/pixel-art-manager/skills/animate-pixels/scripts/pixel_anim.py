#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow>=10"]
# ///
"""pixel_anim.py: pixel art kept as text, drawn as an animated GIF, an animated SVG or a contact sheet.

A sprite file is plain text:

    ms: 150                      delay per frame (default 200); optional
    color C #FF7737              one line per colour: a single character, then #RRGGBB
    color W #FFFFFF
                                 a blank line, then the frames, each a grid, separated by blank lines
    ..CC..
    .CWWC.
    ..CC..

    ......
    .CCCC.
    ......

`.` is always transparent. A line that starts with "# " (hash, space) before the frames is a comment;
`#` alone is a pixel character like any other. Every frame has the same width and height. An unknown character, a
ragged row or a frame of another size stops the run with the line number.

    pixel_anim.py check  <sprite>                          frames, size, colours, loop length
    pixel_anim.py gif    <sprite> -o out.gif [--scale 8]   fixed palette, index 0 transparent, loops
    pixel_anim.py svg    <sprite> -o out.svg [--scale 8] [--dot square|round] [--gap 0.1]
                                                           CSS-animated, no script, plays inside <img>;
                                                           first frame is the still; reduced motion stops it
    pixel_anim.py sheet  <sprite> -o out.svg|out.png [--scale 8]
                                                           every frame side by side, numbered, with its start time
    pixel_anim.py selftest

Logs one ev= line per step on stderr, with the UTC time. Exit 1 on a bad sprite, 2 on a bad call.
"""
from __future__ import annotations

import argparse
import io
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path


def log(ev: str, **kv) -> None:
    fields = " ".join(f"{k}={v}" for k, v in kv.items())
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    print(f"{stamp} pid={os.getpid()} ev={ev} {fields}".rstrip(), file=sys.stderr)


class SpriteError(ValueError):
    pass


@dataclass
class Sprite:
    frames: list[list[str]]
    palette: dict[str, tuple[int, int, int]]
    ms: int

    @property
    def width(self) -> int:
        return len(self.frames[0][0])

    @property
    def height(self) -> int:
        return len(self.frames[0])

    def used(self) -> list[str]:
        return sorted({ch for f in self.frames for row in f for ch in row if ch != "."})


COLOR = re.compile(r"^color\s+(\S)\s+#([0-9a-fA-F]{6})\s*$")


def parse(text: str) -> Sprite:
    ms, palette, frames, cur = 200, {}, [], []
    in_frames = False
    for n, raw in enumerate(text.splitlines() + [""], 1):
        line = raw.rstrip()
        if not in_frames:
            if not line or line.startswith("# ") or line == "#":
                continue
            if line.startswith("ms:"):
                try:
                    ms = int(line.split(":", 1)[1])
                except ValueError:
                    raise SpriteError(f"line {n}: ms needs a whole number of milliseconds")
                if ms < 20:
                    raise SpriteError(f"line {n}: ms {ms} is under 20; browsers and GIF viewers slow such frames down")
                continue
            m = COLOR.match(line)
            if m:
                ch, hexv = m.groups()
                if ch == ".":
                    raise SpriteError(f"line {n}: '.' is always transparent and can't be a colour")
                palette[ch] = tuple(int(hexv[i:i + 2], 16) for i in (0, 2, 4))
                continue
            if line.startswith("color"):
                raise SpriteError(f"line {n}: a colour line is 'color <one character> #RRGGBB'")
            in_frames = True
        if not line:
            if cur:
                frames.append(cur)
                cur = []
            continue
        bad = sorted(set(line) - set(palette) - {"."})
        if bad:
            raise SpriteError(f"line {n}: {''.join(bad)} has no colour line (add 'color {bad[0]} #RRGGBB')")
        if cur and len(line) != len(cur[0]):
            raise SpriteError(f"line {n}: {len(line)} pixels wide, the rows above are {len(cur[0])}")
        cur.append(line)
    if not frames:
        raise SpriteError("no frames: put the grids after the ms and colour lines")
    w, h = len(frames[0][0]), len(frames[0])
    for i, f in enumerate(frames, 1):
        if (len(f[0]), len(f)) != (w, h):
            raise SpriteError(f"frame {i} is {len(f[0])}x{len(f)}, frame 1 is {w}x{h}")
    return Sprite(frames, palette, ms)


def to_gif(s: Sprite, scale: int = 1) -> bytes:
    """Fixed palette: index 0 is transparent, then only the colours the frames use. (Letting Pillow
    pick the palette from RGBA frames writes a full table into every frame and can make a real
    colour index 0, so pixels swap with the background.)"""
    from PIL import Image

    used = s.used()
    index = {ch: i + 1 for i, ch in enumerate(used)}
    flat = [0, 0, 0] + [c for ch in used for c in s.palette[ch]]
    images = []
    for f in s.frames:
        img = Image.new("P", (s.width, s.height), 0)
        img.putpalette(flat)
        for y, row in enumerate(f):
            for x, ch in enumerate(row):
                if ch != ".":
                    img.putpixel((x, y), index[ch])
        if scale > 1:
            img = img.resize((s.width * scale, s.height * scale), Image.NEAREST)
        images.append(img)
    buf = io.BytesIO()
    images[0].save(buf, format="GIF", save_all=True, append_images=images[1:], duration=s.ms,
                   loop=0, disposal=2, transparency=0, optimize=False)
    return buf.getvalue()


def _hex(rgb: tuple[int, int, int]) -> str:
    return "#%02x%02x%02x" % rgb


def _pixels(s: Sprite, frame: list[str], scale: int, dot: str, gap: float, dx: float = 0, dy: float = 0) -> str:
    size = scale * (1 - gap)
    off = scale * gap / 2
    out = []
    for y, row in enumerate(frame):
        for x, ch in enumerate(row):
            if ch == ".":
                continue
            px, py = dx + x * scale + off, dy + y * scale + off
            if dot == "round":
                r = size / 2
                out.append(f'<circle class="c{ord(ch)}" cx="{px + r:g}" cy="{py + r:g}" r="{r:g}"/>')
            else:
                out.append(f'<rect class="c{ord(ch)}" x="{px:g}" y="{py:g}" width="{size:g}" height="{size:g}"/>')
    return "".join(out)


def _style(s: Sprite) -> str:
    return "".join(f".c{ord(ch)}{{fill:{_hex(s.palette[ch])}}}" for ch in s.used())


def to_svg(s: Sprite, scale: int = 8, dot: str = "square", gap: float = 0.0) -> str:
    """One <g> per frame. Each frame shows for its slice of the loop through a CSS keyframe with
    step-end timing, so the frames cut like a GIF's. Frame 1 is visible without CSS animation, so
    the reduced-motion rule (and any viewer without CSS animation) shows a still."""
    n, total = len(s.frames), s.ms * len(s.frames)
    w, h = s.width * scale, s.height * scale
    css = [_style(s)]
    groups = []
    for i, f in enumerate(s.frames):
        if n > 1:
            a, b = 100 * i / n, 100 * (i + 1) / n
            keys = f"0%{{opacity:{1 if i == 0 else 0}}}"
            if i > 0:
                keys += f"{a:.4f}%{{opacity:1}}"
            keys += f"{b:.4f}%{{opacity:0}}100%{{opacity:{1 if i == 0 else 0}}}" if i < n - 1 else ""
            css.append(f"@keyframes f{i}{{{keys}}}")
            css.append(f".f{i}{{animation:f{i} {total}ms step-end infinite}}")
        rest = "" if i == 0 else ' opacity="0"'
        groups.append(f'<g class="f{i}"{rest}>{_pixels(s, f, scale, dot, gap)}</g>')
    css.append("@media (prefers-reduced-motion:reduce){*{animation:none!important}}")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'shape-rendering="crispEdges"><style>{"".join(css)}</style>{"".join(groups)}</svg>\n')


def to_sheet_svg(s: Sprite, scale: int = 8) -> str:
    pad, label = scale, 14
    cw, ch_ = s.width * scale, s.height * scale
    w = pad + len(s.frames) * (cw + pad)
    h = pad + ch_ + label + pad
    cells = []
    for i, f in enumerate(s.frames):
        x = pad + i * (cw + pad)
        cells.append(f'<rect x="{x}" y="{pad}" width="{cw}" height="{ch_}" fill="none" stroke="#c8c8c8"/>')
        cells.append(_pixels(s, f, scale, "square", 0.0, x, pad))
        cells.append(f'<text x="{x}" y="{pad + ch_ + label - 2}">{i + 1} · {i * s.ms} ms</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'shape-rendering="crispEdges"><style>{_style(s)}text{{font:11px system-ui,sans-serif;fill:#666}}</style>'
            f'{"".join(cells)}</svg>\n')


def to_sheet_png(s: Sprite, scale: int = 8) -> bytes:
    from PIL import Image, ImageDraw

    pad, label = scale, 14
    cw, ch_ = s.width * scale, s.height * scale
    img = Image.new("RGBA", (pad + len(s.frames) * (cw + pad), pad + ch_ + label + pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, f in enumerate(s.frames):
        x0 = pad + i * (cw + pad)
        d.rectangle([x0 - 1, pad - 1, x0 + cw, pad + ch_], outline=(200, 200, 200, 255))
        for y, row in enumerate(f):
            for x, c in enumerate(row):
                if c != ".":
                    px, py = x0 + x * scale, pad + y * scale
                    d.rectangle([px, py, px + scale - 1, py + scale - 1], fill=s.palette[c] + (255,))
        d.text((x0, pad + ch_ + 2), f"{i + 1} - {i * s.ms} ms", fill=(102, 102, 102, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _write(path: Path, data: bytes | str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        path.write_text(data)
    else:
        path.write_bytes(data)


def run(args: argparse.Namespace) -> int:
    src = Path(args.sprite)
    log("pixel_anim_start", cmd=args.cmd, sprite=src.name)
    s = parse(src.read_text())
    if args.cmd == "check":
        print(f"{src.name}: {len(s.frames)} frame(s), {s.width}x{s.height}, {len(s.used())} colour(s) "
              f"{''.join(s.used())}, {s.ms} ms a frame, loop {s.ms * len(s.frames)} ms")
        log("pixel_anim_ok", cmd="check", frames=len(s.frames))
        return 0
    out = Path(args.out)
    if args.cmd == "gif":
        if out.suffix.lower() != ".gif":
            raise SystemExit("gif needs -o <file>.gif")
        data = to_gif(s, args.scale)
    elif args.cmd == "svg":
        if out.suffix.lower() != ".svg":
            raise SystemExit("svg needs -o <file>.svg")
        data = to_svg(s, args.scale, args.dot, args.gap)
    else:
        suffix = out.suffix.lower()
        if suffix not in (".svg", ".png"):
            raise SystemExit("sheet needs -o <file>.svg or <file>.png")
        data = to_sheet_svg(s, args.scale) if suffix == ".svg" else to_sheet_png(s, args.scale)
    _write(out, data)
    log("pixel_anim_written", cmd=args.cmd, out=out, bytes=len(data), frames=len(s.frames))
    return 0


def selftest() -> int:
    import xml.etree.ElementTree as ET
    from PIL import Image

    failed = 0

    def eq(name, got, want):
        nonlocal failed
        if got != want:
            failed += 1
            print(f"FAIL {name}\n  got  {got!r}\n  want {want!r}")
        else:
            print(f"ok   {name}")

    good = "ms: 100\ncolor A #ff0000\ncolor B #0000ff\n\n.A.\nABA\n.A.\n\n...\n.B.\n...\n"
    s = parse(good)
    eq("parse: frames, size, ms", (len(s.frames), s.width, s.height, s.ms), (2, 3, 3, 100))

    def err(text):
        try:
            parse(text)
        except SpriteError as e:
            return str(e)
        return "no error"

    eq("unknown character names the fix", err("color A #ff0000\n\nAZ\n"), "line 3: Z has no colour line (add 'color Z #RRGGBB')")
    eq("ragged row", err("color A #ff0000\n\nAA\nA\n").startswith("line 4: 1 pixels wide"), True)
    eq("frames of two sizes", err("color A #ff0000\n\nAA\n\nAAA\n"), "frame 2 is 3x1, frame 1 is 2x1")
    eq("'.' can't be a colour", err("color . #000000\n\n.\n").endswith("can't be a colour"), True)
    eq("no frames", err("ms: 100\n").startswith("no frames"), True)
    eq("'#' is a pixel, '# ' a comment", parse("# a note\ncolor # #d97757\n\n##\n").frames, [["##"]])

    gif = Image.open(io.BytesIO(to_gif(s, scale=2)))
    eq("gif: size scaled, frames, loops", (gif.size, gif.n_frames, gif.info.get("loop")), ((6, 6), 2, 0))
    gif.seek(0)
    eq("gif: transparent is index 0, corner is transparent", (gif.info.get("transparency"), gif.getpixel((0, 0))), (0, 0))
    rgb = gif.convert("RGBA")
    eq("gif: the centre is blue in frame 1", rgb.getpixel((2, 2))[:3], (0, 0, 255))
    eq("gif: palette holds only used colours", len(gif.getpalette()) // 3 >= 3, True)

    svg = to_svg(s, scale=4)
    root = ET.fromstring(svg)
    ns = "{http://www.w3.org/2000/svg}"
    eq("svg: viewBox", root.get("viewBox"), "0 0 12 12")
    eq("svg: one group per frame, frame 2 hidden at rest", [g.get("opacity") for g in root.iter(ns + "g")], [None, "0"])
    eq("svg: reduced motion stops it", "prefers-reduced-motion" in svg, True)
    eq("svg: no script", "<script" in svg, False)
    eq("svg: 5 + 1 pixels drawn", len(list(root.iter(ns + "rect"))), 6)
    eq("svg: round dots", len(list(ET.fromstring(to_svg(s, 4, "round")).iter(ns + "circle"))), 6)
    eq("svg: one frame has no animation", "@keyframes" in to_svg(parse("color A #ff0000\n\nA\n")), False)

    sheet = ET.fromstring(to_sheet_svg(s))
    eq("sheet svg: a label per frame", [t.text for t in sheet.iter(ns + "text")], ["1 · 0 ms", "2 · 100 ms"])
    png = Image.open(io.BytesIO(to_sheet_png(s)))
    eq("sheet png: wide enough for both frames", png.size[0] > 2 * 3 * 8, True)
    print(f"{failed} failed")
    return 1 if failed else 0


def main() -> int:
    p = argparse.ArgumentParser(description="Pixel art kept as text, drawn as a GIF, an animated SVG or a contact sheet.")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("check", "gif", "svg", "sheet"):
        q = sub.add_parser(name)
        q.add_argument("sprite")
        if name != "check":
            q.add_argument("-o", "--out", required=True)
            q.add_argument("--scale", type=int, default=8, help="screen pixels per sprite pixel (default 8)")
        if name == "svg":
            q.add_argument("--dot", choices=("square", "round"), default="square")
            q.add_argument("--gap", type=float, default=0.0, help="space between pixels, as a share of one (0 to 0.5)")
    sub.add_parser("selftest")
    args = p.parse_args()
    if args.cmd == "selftest":
        return selftest()
    if getattr(args, "scale", 1) < 1 or not 0 <= getattr(args, "gap", 0) <= 0.5:
        p.error("--scale is 1 or more; --gap is 0 to 0.5")
    try:
        return run(args)
    except SpriteError as e:
        log("pixel_anim_error", msg=f'"{e}"')
        print(f"{args.sprite}: {e}", file=sys.stderr)
        return 1
    except FileNotFoundError as e:
        log("pixel_anim_error", msg=f'"{e}"')
        print(f"no such file: {e.filename}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
