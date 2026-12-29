---
name: animate-pixels
description: Draw or edit small pixel art and animations as plain text, then turn them into a looping GIF (fixed palette, real transparency), an animated SVG that plays inside an <img> tag on a GitHub README or a website with no script, or a contact sheet of every frame for review. Use when someone wants a pixel icon, sprite, LED-matrix or clock animation, a README or portfolio-card animation, "make a GIF of this", "animate this icon", "pixel art", "sprite sheet", or "a contact sheet of the frames". Not for vector icons in a line style (icon-manager:draw-icon) or for screen recordings.
---

# Animate pixels

Pixel art stays readable and diffable when it is text: one character per pixel, one blank line between frames.
This skill keeps the art in a sprite file and draws it three ways from the same file, so the GIF, the SVG and the
review sheet can't drift apart.

## Scripts

| Script | What it does | When to use | Command |
|---|---|---|---|
| `scripts/pixel_anim.py check` | Parses a sprite and prints its frames, size, colours and loop length | After each edit; it names the line of any error | `scripts/pixel_anim.py check <sprite>` |
| `scripts/pixel_anim.py gif` | A looping GIF: palette index 0 is transparent, then only the colours used; scaled with hard edges | Chat apps, devices that take GIFs (an LED clock), anywhere SVG is not allowed | `scripts/pixel_anim.py gif <sprite> -o out.gif --scale 8` |
| `scripts/pixel_anim.py svg` | An animated SVG: one group per frame, cut with CSS `step-end` keyframes; no script, no outside font; frame 1 is the still, and reduced motion stops there | A README, a website card, docs: sharp at any size and usually smaller than the GIF | `scripts/pixel_anim.py svg <sprite> -o out.svg --scale 8 [--dot round --gap 0.12]` |
| `scripts/pixel_anim.py sheet` | Every frame side by side, numbered, with its start time | Reviewing the animation as stills, frame by frame, before shipping it | `scripts/pixel_anim.py sheet <sprite> -o sheet.png` (or `.svg`) |
| `scripts/pixel_anim.py selftest` | The tests on made-up sprites | After changing the script | `scripts/pixel_anim.py selftest` |

The script runs with `uv run --script` (the shebang does it) and fetches Pillow itself; the SVG and SVG-sheet
paths need no Pillow. Each run logs `ev=` lines with the UTC time on stderr.

## The sprite file

```text
# A heart that beats.            a line starting with "# " is a comment
ms: 160                          delay per frame; default 200, at least 20
color R #e53935                  one line per colour: one character, then #RRGGBB
color W #ffffff

.RR..RR.                         "." is always transparent
RWRRRRRR
...                              every frame has the same width and height
```

`examples/heart.txt` is a complete one. Pick letters that hint at the colour (`R` red, `r` dark red, `W` white):
the grid then reads as a picture in a code review.

## Steps

1. **Draw frame 1 first,** as the still that stands for the whole animation. It is what reduced motion, a
   thumbnail and a link preview show.
2. **Add frames,** changing as few pixels as the motion needs. Run `check` after each edit.
3. **Look at the frames as stills:** `sheet`, then read the PNG. Look for a pixel that jumps, a colour used once
   by mistake, an outline that changes width.
4. **Draw the output** the place needs (table above), at the size it is shown: `--scale` so one sprite pixel is a
   whole number of screen pixels.
5. **Look at it moving,** in the real place: the README on GitHub, the card in a browser, the device. For an SVG in
   an `<img>`, open the SVG on its own and read each group's computed opacity over a loop to prove exactly one
   frame shows at a time.

## Bigger scenes

For a scene (an icon beside scrolling text, cards that slide), keep one sprite per moving part and compose them in
one SVG: draw each glyph or frame once in `<defs>` and place it with `<use>`, move text in whole-pixel steps
with `steps()` timing, and clip each region with a `clipPath`. Keep it under about 100 KB for a web card. Give
the scene its own generator script with a `--check` mode that fails when the art changed and the SVG was not
drawn again, and run that check before each push.

## Don't

- Don't let the GIF writer pick its own palette from full-colour frames: it can make a real colour index 0, the
  transparent one, and pixels swap with the background.
- Don't add a script or an outside font to the SVG: `<img>` and GitHub drop both.
- Don't copy a character or a logo someone else owns into a public sprite.

## Task management

For an animation with several parts, track one task per sprite: `TaskCreate` with the sprite's file, and mark it
done after its `sheet` was read and the output was looked at in place. Ask with `AskUserQuestion` only when the
look is a real choice (two palettes, round or square pixels): render both and put them side by side in the question.
