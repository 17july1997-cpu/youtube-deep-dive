---
name: youtube-deep-dive
description: "Invoke this skill immediately whenever a message contains a YouTube URL (youtu.be or youtube.com) and the user wants anything done with that video. This skill owns all YouTube video processing: extracting transcripts, analyzing content, building knowledge guides, creating reference documents, producing deep-dive research, or generating structured output to feed another LLM. The trigger is simple: YouTube URL plus any processing intent, however phrased. Skip this skill only when the user is asking about YouTube as a platform, looking for video recommendations, or reviewing video metadata (thumbnails, titles, channel stats) without a specific video to process."
---

# YouTube Deep Dive

This skill does two things: **faithful capture** and **independent research augmentation**. Both are mandatory. Neither is optional.

Capture is the baseline: everything the video says (transcript), and optionally everything the video shows (frames). The research is a second pass that interrogates the video: what's true, what's missing, what the real world looks like, and what's happened since. The final guide should be more valuable than the video itself, not just a labeled transcript with a few supporting links.

The test for a good output: would someone who read this guide know more about the topic than someone who watched the video? If yes, the research layer did its job. If not, it was garnish.

Anything Claude adds from external research is clearly labeled `[Added by research]`. Anything read from the video's frames (video-analysis mode) is labeled `[From video frames]` with a timestamp. You always know what came from the video versus what came from elsewhere.

## How this skill runs

1. **Step 1 (below)**: ask the intake questions and wait for answers.
2. **Steps 2 through 7**: follow `references/phases.md` in order. It is the execution manual (transcript extraction, claim inventory, research interrogation, challenge gate, synthesis, save).
3. **Step 2.5 (optional)**: if the user chose video analysis, run the visual extraction pass per `references/video-pipeline.md` before the claim inventory.
4. **Output formats and examples**: load `references/annex.md` at synthesis time (Step 6) for Format A / Format D and the calibration examples.

Load reference files on demand, only what the current step needs. Do not load everything up front.

## Step 1: Upfront Questions

Before doing anything else, ask the user these questions together in one message, and wait for all answers before proceeding.

**Question 1 - Analysis mode:**
> How should I capture the video?
>
> **Transcript only** - fastest. I work from what the video says. Best for talks, interviews, podcasts, and anything where the audio carries the content.
>
> **Transcript + Video analysis** - I also extract and read the actual frames (slides, on-screen code, diagrams, demos, UI, charts). Best when the value is in what's shown, not just said. This is what unlocks the depth dial below.

If the user chose **Transcript + Video analysis**, also ask the frame-depth question from `references/video-pipeline.md` (balanced-scene / focus range / high-res). Suggest a default based on the video's apparent type (slides or UI demo leans toward frames on and high-res; a talking-head podcast leans toward transcript only), but the user's choice always wins.

**Question 2 - Format:**
> Which format do you want for the knowledge guide?
>
> **A - Concept-First Knowledge Guide**: Organized by concept/topic (like documentation or a wiki). Best when the video covers a framework, technique, or domain you want to reference repeatedly.
>
> **D - Complete Handbook**: Everything in one place, chapter-style, maximally faithful to the video's flow. Best when you want a faithful record of what the video teaches, in the order it teaches it.

**Question 3 - Research depth:**
> How deep should I go on Reddit/GitHub/web research?
>
> **Light** - 3-5 sources per platform, quick pass (~5 min total)
> **Standard** - 8-10 sources, cross-referenced, balanced (recommended)
> **Deep** - 15+ sources, exhaustive coverage (~15-20 min total)

Research depth and frame depth are independent: choosing Deep research does not force more frames, and choosing high-res frames does not force Deep research. Wait for all answers before proceeding to Step 2.

## Constraints

- No em dashes in any output. Use commas, periods, or colons.
- Length follows depth (see `references/phases.md`): cut anything that does not change what the reader would do next. Do not pad, and do not truncate substance to hit a number.
- Video analysis runs only when the user chose it. If it fails on a run the user asked for, surface the downgrade, do not silently return transcript-only.
- Ported video code preserves upstream attribution: see `ATTRIBUTION.md`.
