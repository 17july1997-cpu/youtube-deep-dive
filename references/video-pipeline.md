# Video Pipeline Reference (Step 2.5)

This is the visual extraction pass. It runs ONLY when the user chose "Transcript + Video analysis" at intake. It sits between Step 2 (transcript) and Step 3 (claim inventory): the frames it surfaces become cited entries in the claim inventory and, at synthesis, `[From video frames]` blocks.

The mechanism (from bradautomates/claude-video, see ATTRIBUTION.md): ffmpeg extracts the frames that matter, and Claude reads the JPEGs with the native `Read` tool. There is no external vision API. Frames cost image tokens, nothing else.

Scripts live in this skill's `scripts/`. In the commands below, `${SKILL_DIR}` is this skill's directory.

---

## The frame-depth dial (ask this when video analysis was chosen)

Ask a second question after the user picks video analysis. It is independent of research depth.

> How deep on the frames?
>
> **Balanced** (default): scene-aware sampling at 512px. Captures slide changes, code diffs, diagram reveals, UI transitions. Good for most talks and tutorials.
>
> **Focus a segment**: same sampling but denser over a time range you name (for example 12:00 to 15:00). Best when only part of the video is visual.
>
> **High-res**: 1024px frames for small on-screen text or dense code. Roughly 4x the image tokens, so it may need a budget override.

**Modality-based suggested default** (offer it, the user overrides freely):
- Slide decks, coding screencasts, UI walkthroughs, product demos, charts/benchmarks: default to Balanced, suggest High-res if the text looks small.
- Talking-head interviews, podcasts, panels, vlogs: video analysis is usually optional; if chosen, Balanced is plenty.

Depth to flags:

| Depth | Command flags |
|---|---|
| Balanced | `--detail balanced` |
| Focus a segment | `--detail balanced --start MM:SS --end MM:SS` |
| High-res | `--detail balanced --resolution 1024` |
| Exhaustive (rare) | `--detail token-burner` (warns past 250 frames) |

---

## Substeps

### 1. Acquire + extract (one command)

`visual_pass.py` validates the source (YouTube only, single video), checks duration against a cap before downloading, downloads a bounded copy, extracts frames, enforces the per-run image-token budget, and prints a manifest. It deletes the heavy video immediately and cleans up on any failure.

```bash
python3 "${SKILL_DIR}/scripts/visual_pass.py" "<VIDEO_URL>" \
  --detail balanced --json
```

Add `--resolution 1024` for high-res, `--start MM:SS --end MM:SS` for focus, `--cookies chrome` only if the video needs your browser session (opt-in), `--allow-token-overrun` only if the budget refusal is expected and acceptable.

The JSON manifest contains `frames` (each with `path`, `t` seconds, `mmss`), `count`, `est_image_tokens`, `token_budget`, `strategy`, `workdir`, and `cleanup_hint`.

If the command errors (no video available, over the duration cap, over the token budget), do NOT silently continue transcript-only. The user asked for video analysis: surface the failure and the reason, then ask whether to proceed transcript-only, narrow the range, or raise the budget. This is the fail-closed rule.

### 2. Read the frames (batched)

Read the JPEGs with the `Read` tool in CHRONOLOGICAL BATCHES of about 16 frames per message (parallel `Read` calls within one message). Do not attempt all frames in a single giant message: batching bounds the context spike and lets a late failure resume from the last completed batch. After each batch, write a compact observation block before reading the next batch, so work already done is never lost.

(The exact safe batch size is tuned by the Read-limit benchmark in the build's Stage 5. Until then, 16 is the working default.)

### 3. Record observations (schema)

For each batch, record a short list. One line per frame that carries information the transcript does not:

```
[From video frames] batch N (t=MM:SS .. MM:SS)
- t=MM:SS  <what is visible that the narration does not state>  (legibility: high|medium|low)
- t=MM:SS  <on-screen code / diagram / number / UI state>  (legibility: ...)
```

Skip frames that add nothing over the transcript. Do not narrate every frame. Capture: on-screen code, architecture diagrams, benchmark tables and numbers, UI states, slide titles and bullets, anything shown-but-not-said.

### 4. Fold into the claim inventory (Step 3)

Merge the visual observations into the Step 3 claim inventory, each keeping its `t=MM:SS`. These become first-class claims the research pass (Step 4) can interrogate, and `[From video frames]` blocks at synthesis (Step 6).

### 5. Clean up

After the frames are read and observations recorded, remove the working directory:

```bash
python3 "${SKILL_DIR}/scripts/visual_pass.py" "<workdir-from-manifest>" --cleanup
```

Skip cleanup only if you passed `--keep-artifacts` and expect follow-up questions on the same video.

---

## Provenance rules for [From video frames]

These are non-negotiable, they are what keep a misread frame from becoming a stated fact:

1. **Every visual claim carries a `t=MM:SS`.** No timestamp, no claim.
2. **Legibility is labeled.** If on-screen text is small or blurry, mark it `(legibility: low)` and hedge the reading ("appears to show ..."). For High-res re-reads, note it.
3. **Contradictions are surfaced, not resolved silently.** If a frame shows something that conflicts with the narration or the transcript (a number, a claim, a result), present both and flag the conflict. Do not pick a winner without saying why.
4. **Visual facts follow the same length discipline.** Fold `[From video frames]` content into the guide the same way as any other section, per the depth calibration in `references/phases.md`: cut anything that does not change what the reader would do next.

---

## Resource ceilings (built into the scripts)

- Single video only; playlist URLs are rejected. Duration cap 7200s (2h) unless a `--start/--end` focus is given.
- Download: bounded format (<=720p by default), `--max-filesize 600M`, socket timeout, retry cap, 15-minute subprocess timeout.
- Extraction: hard frame cap 300, resolution cap 1920px, 200MB free-disk check, per-ffmpeg timeout.
- Per-run image-token budget defaults to 30000 (estimate is provisional, `w*h/750`); exceeding it requires `--allow-token-overrun`.
- Cookies are opt-in (`--cookies <browser>`), passed as an argument list (never a shell string), and never logged.
- The working directory is a private temp dir, cleaned on failure and after the frames are read.

---

## Optional ASR fallback (rare)

If Step 2's four caption methods all fail (no captions in any language), speech-to-text is an opt-in fallback, not run by default. Offer it: "No captions found. I can transcribe the audio locally with Whisper if you have it installed, or you can paste a transcript." Only proceed with ASR if the user opts in and a local/configured Whisper is available. This keeps the skill dependency-light: the caption methods cover the large majority of videos, and hosted Whisper (an API key) is deliberately not required.
