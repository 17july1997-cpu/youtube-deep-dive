# Attribution

The video-analysis capability in this skill (the visual extraction pass, `scripts/frames.py`, and `scripts/visual_pass.py`) is a clean-room reimplementation informed by the design of:

- **claude-video** by bradautomates, MIT License. https://github.com/bradautomates/claude-video

No source files were copied verbatim. The scripts here were written independently from the documented behavior of that project. The approach adopted from it:

- Frame extraction via ffmpeg with three strategies (scene detection, keyframe-only, uniform sampling) and a static-content fallback.
- Perceptual deduplication of near-identical frames using small grayscale thumbnails and a mean-absolute-difference threshold.
- Duration-adaptive frame budgets.
- Delivery to Claude via the native `Read` tool on extracted JPEGs tagged with `t=MM:SS` markers, rather than an external vision API.

## MIT License notice (upstream: bradautomates/claude-video)

```
MIT License

Copyright (c) bradautomates

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Source-to-port map

| This skill | Informed by (concept only) |
|---|---|
| `scripts/frames.py` extraction state machine | claude-video `skills/watch/scripts/frames.py` extraction strategies |
| `scripts/frames.py` perceptual dedup | claude-video `dedupe_perceptual` (16x16 grayscale, mean-abs-diff) |
| `scripts/frames.py` duration-band budgets | claude-video `auto_fps` / `auto_fps_focus` |
| `scripts/visual_pass.py` acquire + manifest | claude-video `watch.py` / `download.py` orchestration |
| Native `Read` delivery with `t=MM:SS` | claude-video `/watch` SKILL.md frame-delivery step |

If exact upstream copyright holder names differ from the placeholder above, update the notice to match the upstream `LICENSE` file verbatim before distributing.
