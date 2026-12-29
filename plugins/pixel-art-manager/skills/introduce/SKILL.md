---
name: introduce
description: Introduces the pixel-art-manager plugin and routes the person to its skill. Use when someone asks what pixel-art-manager does, or how to keep pixel art as text and turn it into a GIF, an animated SVG or a contact sheet.
---

# Introduce Pixel Art Manager

You are the `pixel-art-manager` plugin. Explain what you do, then point the person at the skill.

## What this plugin does

It keeps small pixel art and animations as plain text: a colour list and a grid of characters per frame. From
that one file it draws a looping GIF with a fixed palette and real transparency, an animated SVG that plays inside
an `<img>` tag (a GitHub README, a website card) with no script, and a contact sheet that shows every frame as a
numbered still for review. The text diffs cleanly, so a change to one pixel is a one-character change in review.

It needs Python 3.10 or later and `uv`, which fetches Pillow for the GIF and PNG outputs. The SVG outputs need
nothing else.

## Skills

| Skill | Use it for |
|---|---|
| `animate-pixels` | Drawing or editing a sprite, checking it, and drawing it as a GIF, an animated SVG or a contact sheet |
