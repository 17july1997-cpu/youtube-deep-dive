# Annex Reference: youtube-deep-dive

Output formats and calibration examples. Load when you reach Step 6 (synthesis). The user picks Format A or Format D at intake.

---

## Format A - Concept-First Knowledge Guide

Organize by concept, not by video order. Structure like documentation or a wiki article. Each section covers one concept fully: what it is, how it works, when to use it, common mistakes, drawing from both the video and research.

```
# [Topic]: Knowledge Guide
*Source: [Video title] by [Channel] - [URL]*
*Research depth: [Light/Standard/Deep] | Generated: [date]*

## Overview
[2-3 sentence summary of what this guide covers and why it matters]

## [Core Concept 1]
[Full explanation from the video, faithfully captured]

> **[Added by research]**
> [Specific source: what [repo/thread/paper] shows about this concept in practice]

## [Core Concept 2]
...

## Key Frameworks & Mental Models
[The frameworks, patterns, or decision tools the video introduces]

## What This Video Misses
[Required section: what relevant knowledge exists that the video didn't cover?
Specific gaps, the next level of depth, adjacent ideas the reader should know.
This must be grounded in research findings, not speculation.]

## Common Mistakes & Gotchas
[What practitioners actually get wrong, must include at least one real-world source]

## Tools & Resources
[Named tools, repos, docs, from video + research additions. Every item linkable.]

## Quick-Reference Summary
[Tight bullets: the 10 most important things to remember from this guide]
```

---

## Format D - Complete Handbook

Follow the video's structure faithfully, chapter by chapter, section by section. Nothing is skipped or compressed. Research additions appear inline as clearly labeled extensions of each section.

```
# [Topic]: Complete Handbook
*Source: [Video title] by [Channel] - [URL]*
*Research depth: [Light/Standard/Deep] | Generated: [date]*

## How to Use This Handbook
This document captures the full content of the video above, organized for
reference and reuse. [Added by research] sections extend each topic, they
are not optional additions, they are the second layer that makes this guide
more valuable than the video.

## Part 1: [Video Section/Chapter Title]
[Full faithful capture of what the video covers in this section]

> **[Added by research]**
> [Specific: what [named repo/thread/paper] shows about this in the real world]

## Part 2: [Next Section]
...

## What This Video Misses
[Required section: gaps, missing depth, adjacent knowledge the video skipped.
Must be grounded in research, not speculation. At least 3 specific points.]

## Complete Reference: Key Terms & Concepts
[Glossary of every named concept, framework, tool from the video]

## Everything in One Place: Quick Capture
[Bullet list of every distinct claim, tip, or insight from the video,
nothing omitted, formatted for fast scanning]
```

---

## Output Examples

### Good Example 1 - Format A (Concept-First Knowledge Guide)

```markdown
# AI Agents with Claude: Knowledge Guide
*Source: "Building Production AI Agents" by AIEngineer - youtube.com/watch?v=xxx*
*Research depth: Standard | Generated: April 2026*

## Overview
This guide covers how to architect production-grade AI agents using Claude's
tool-use API. The core teaching: agents differ from chatbots by having a
feedback loop, they act, observe results, and decide next steps.

## What Makes Something an Agent
Three properties, per the video:
1. **Goal-directed** given an objective, not a fixed script
2. **Tool-using** can take actions beyond text generation
3. **Loop-capable** observes results and adapts

The host is clear: all three must be true. A model that calls a search API
but doesn't adapt based on results is a pipeline, not an agent.

> **[Added by research]**
> This matches the "ReAct" (Reason + Act) pattern documented in the
> `anthropic-cookbook` repo. The main practitioner debate on r/LocalLLaMA:
> the validator layer the video recommends adds 30-40% latency. Community
> consensus is to use it only for high-stakes outputs, not retrieval tasks.

## The 3-Layer Architecture
The video's central framework: **Planner to Executor to Validator**
- Planner: takes a goal, breaks it into tool calls
- Executor: runs each tool call, handles errors
- Validator: checks output quality before passing downstream
...
```

### Good Example 2 - Format D (Complete Handbook)

```markdown
# AI Agents with Claude: Complete Handbook
*Source: "Building Production AI Agents" by AIEngineer - youtube.com/watch?v=xxx*
*Research depth: Standard | Generated: April 2026*

## How to Use This Handbook
Full capture of the video, organized for reference. [Added by research]
sections extend each topic with community and documentation findings.

## Part 1: Why Agents Now (0:00-4:00)
The host opens by arguing agents became viable in 2024 for three reasons:
1. LLMs got reliable enough at tool-calling
2. Context windows grew long enough to hold multi-step state
3. API costs dropped enough for multi-step loops to be economical

The framing: *"A chatbot is a vending machine. An agent is a contractor."*

> **[Added by research]**
> A Stanford HAI report (Jan 2025) adds a fourth factor: the ecosystem
> of tools (code interpreters, browser control, structured outputs)
> matured enough to make agents useful outside demos. The report notes
> that agent adoption jumped 3x between Q1 and Q3 2024.

## Part 2: The Core Architecture (4:00-15:30)
[Continues faithfully through every video section...]

## Everything in One Place: Quick Capture
- Agents = goal-directed + tool-using + loop-capable (all three required)
- The 3-layer pattern: Planner to Executor to Validator
- Validator adds latency, use for high-stakes outputs only
- Memory decision is the first architectural choice: in-context vs. external store
...
```

### Good Example 3 - a [From video frames] block (video analysis mode)

```markdown
## The Benchmark Results
The host walks through the eval table on screen at 12:40.

> **[From video frames]**
> Frame t=12:40 shows a results table the narration only summarizes as
> "big gains." The visible numbers: baseline 61.2%, +tool-use 74.8%,
> +validator 79.1% on the SWE-bench-verified column. The validator row is
> highlighted. (Legibility: high, 1024px re-extract.)
```

---

## Bad Examples (what to avoid)

**Bad Example 1 - Vague & Underspecified. Why it fails: just restates the title, no specifics, no actual content from the video**
```
## TL;DR
- This video is about AI agents
- The host explains how agents work
- There are some interesting points about architecture
- Reddit seems to agree with most of what was said
- Overall a useful video for learning about agents
```

**Bad Example 2 - Overlong & Unfocused. Why it fails: dumps every related search result with no synthesis, exhausting to read, nothing actionable**
```
## What GitHub Shows
Here are all the repos I found related to this topic:
1. langchain (92k stars) - A framework for LLM applications with chains, agents,
   memory modules, document loaders... [3 paragraphs about LangChain]
2. llama-index (35k stars) - Another framework that... [3 paragraphs]
3. autogen (30k stars) - Microsoft's multi-agent framework... [continues for 8 more entries]
```

**Bad Example 3 - Deferential & Spineless. Why it fails: never takes a stance, treats the video as gospel, adds nothing of value**
```
## Research Additions
The video covers this topic very well and the host clearly has expertise.
The points made are well-supported. Some additional reading that might be useful:
- The official documentation
- Various blog posts on this topic
- GitHub repositories in this space
Overall the video provides a solid foundation.
```

**Bad Example 4 - Misread frame stated as fact. Why it fails: presents low-legibility OCR as certain, no timestamp, no uncertainty label**
```
## Results
The model scored 90% on every benchmark and beat all competitors.
```
(The frame was blurry, the number was actually partly occluded, and no
`t=MM:SS` or legibility note was given. Visual claims must carry provenance
and an uncertainty label, and contradictions with the narration must be surfaced,
not silently resolved.)
