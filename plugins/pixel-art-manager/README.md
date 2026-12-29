# pixel-art-manager

Pixel art kept as plain text, drawn three ways from one file:

- **GIF**: loops, fixed palette, real transparency, scaled with hard edges.
- **Animated SVG**: plays inside an `<img>` tag (GitHub READMEs, website cards), with no script. Frame 1 is the
  still, and `prefers-reduced-motion` stops the animation there.
- **Contact sheet**: every frame side by side, numbered, with its start time.

```text
ms: 160
color R #e53935
color W #ffffff

.RR..RR.
RWRRRRRR
RRRRRRRR
.RRRRRR.
..RRRR..
...RR...
```

```
skills/animate-pixels/scripts/pixel_anim.py check skills/animate-pixels/examples/heart.txt
skills/animate-pixels/scripts/pixel_anim.py gif   skills/animate-pixels/examples/heart.txt -o heart.gif --scale 8
skills/animate-pixels/scripts/pixel_anim.py svg   skills/animate-pixels/examples/heart.txt -o heart.svg --dot round --gap 0.12
skills/animate-pixels/scripts/pixel_anim.py sheet skills/animate-pixels/examples/heart.txt -o heart-sheet.png
```

Needs Python 3.10 or later and [uv](https://docs.astral.sh/uv/), which fetches Pillow for the GIF and PNG outputs.
Start with `/pixel-art-manager:introduce`.
