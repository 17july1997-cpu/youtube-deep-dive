# Phases Reference: youtube-deep-dive

Full operational detail for the workflow. SKILL.md gives the overview and the intake gate; this file is the execution manual for Steps 2 through 7. Step 2.5 (the optional visual extraction pass) lives in `references/video-pipeline.md` and runs only when the user chose video analysis at intake.

---

## Step 2: Extract the Transcript

Announce: "Pulling transcript..."

Extract the video ID from the URL first. For `https://youtu.be/4KAF72BTyCE` the ID is `4KAF72BTyCE`. For `https://www.youtube.com/watch?v=4KAF72BTyCE` also `4KAF72BTyCE`.

Try each method in order, stopping at the first success:

**Method 1 - yt-dlp with Chrome cookies (macOS primary method):**
```bash
yt-dlp --cookies-from-browser chrome --write-auto-sub --skip-download \
  --sub-lang en --convert-subs srt \
  -o "/tmp/yt_<VIDEO_ID>" "<VIDEO_URL>"
```
Then read `/tmp/yt_<VIDEO_ID>.en.srt`. If Chrome fails, try `safari` in place of `chrome`.

**Method 2 - yt-dlp without cookies (may work for some videos):**
```bash
yt-dlp --write-auto-sub --skip-download --sub-lang en --convert-subs srt \
  -o "/tmp/yt_<VIDEO_ID>" "<VIDEO_URL>"
```

**Method 3 - youtube-transcript-api (fallback, note: may be IP-blocked on some machines):**
```bash
python3 -c "
from youtube_transcript_api import YouTubeTranscriptApi
api = YouTubeTranscriptApi()
t = api.fetch('<VIDEO_ID>')
snippets = list(t)
print('\n'.join(s.text for s in snippets))
"
```

**Method 4 - yt-dlp, any available language:**
```bash
yt-dlp --cookies-from-browser chrome --list-subs "<VIDEO_URL>"
```
Pick the best available language, download it, note it, you will translate in Step 3.

**Optional ASR fallback (only if all caption methods fail):** if the video genuinely has no captions in any language, a local or configured speech-to-text pass is a documented, opt-in fallback. It is NOT required and NOT run by default: the four caption methods above cover the large majority of videos, and ASR adds a dependency. Offer it, do not force it. See "Optional ASR fallback" in `references/video-pipeline.md`.

**If all methods fail (and ASR is declined or unavailable):** Tell the user which methods were tried and why they failed, then ask:
> "I couldn't pull the transcript automatically. Could you paste the transcript, or describe what the video covers? I'll continue from there."

**Playlist detection:** If the URL is a YouTube playlist, extract transcript for each video. Synthesize them into a single unified guide, noting which video each section comes from.

**Long video handling:** If the transcript exceeds ~80,000 characters (~60 min of speech), process it in chunks by section/chapter. Use the video chapters (if available) as natural split points. Synthesize each chunk, then merge into a single coherent guide. Tell the user: "This is a long video, processing in [N] sections."

---

## Step 2.5: Visual Extraction Pass (only when video analysis was chosen)

If the user chose "Transcript + Video analysis" at intake, run the visual extraction pass now, between the transcript (Step 2) and the claim inventory (Step 3). Full contract, scripts, depth dial, and Read orchestration are in `references/video-pipeline.md`. If the user chose "Transcript only", skip this step entirely and go to Step 3.

---

## Step 3: Parse Metadata and Build a Claim Inventory

While the transcript is being processed, also fetch:
- Video title, channel name, description (first 500 chars), upload date

If the transcript is non-English: translate it to English before analysis.

Then do a **claim inventory**, the foundation for the research interrogation in Step 4. Extract and list:
- The video's central thesis (one sentence)
- Every substantive claim the video makes (things asserted as true, recommended, or warned against)
- Named frameworks, patterns, or mental models introduced
- Named tools, repos, companies, papers, or people cited
- Things the video explicitly says are NOT important, or dismisses

If the visual extraction pass ran (Step 2.5), also fold in the visual observations: on-screen code, architecture diagrams, numeric results, UI states, and slide content the transcript never states. Each visual claim carries its `t=MM:SS` provenance so it can be cited in synthesis.

This list doesn't appear in the output, it is your working document for Step 4. The more precise this list, the more targeted the research will be.

---

## Step 4: Research Interrogation Pass

Announce: "Running research interrogation..."

This is not a sweep for supporting material. It's a structured interrogation of the video's claims and gaps. Use the claim inventory from Step 3 as your target list.

**Run the following 6 questions as your research agenda. Every Standard/Deep run must answer all 6. Light runs must answer at least 4.**

**Q1 - Claim validation**: Which of the video's key claims hold up? Search for practitioner experience, papers, or documentation that confirms or qualifies the video's assertions. What does the community say actually happens when they try this?

**Q2 - What the video missed**: What relevant knowledge exists on this topic that the video didn't cover? Think: adjacent frameworks, known failure modes, important nuance, the next level of depth the video stopped short of.

**Q3 - Practitioner reality**: What are people actually doing in the wild? Search GitHub for implementations, Reddit for war stories, forums for "what I wish I knew." The gap between what sounds good theoretically and what people actually implement is often the most valuable research finding.

**Q4 - Concrete artifacts**: Find at least 2-3 specific, linkable artifacts: a GitHub repo with real usage, a paper or article that goes deeper, a tool or startup that's built on this idea, a case study. Commentary without artifacts is not enough.

**Q5 - What changed since the video**: Check publication dates. If the video is more than 6 months old, what's developed since? New tools released, claims that aged poorly, things the space has moved on from?

**Q6 - Contradictions and tensions**: What pushes back on the video's framing? Not nitpicking, genuine alternative views, documented failure cases, or expert disagreement that a reader should know about.

**Depth calibration:** Light: answer Q1, Q3, Q4 and Q6, searching only until each has one solid answer. Standard: answer all six, following the strongest leads rather than a fixed number of searches. Deep: answer all six and chase the threads, issues and citations behind them.

Length follows depth: a Light guide is something a reader finishes in one sitting, a Deep guide is a reference they return to. Cut anything that does not change what the reader would do next; do not pad, and do not truncate substance to hit a number.

**Research quality bar**: Every `[Added by research]` block must name at least one specific source: a repo, a thread, a paper, a tool, a company. "The community generally agrees..." without attribution fails this bar.

---

## Step 5: Challenge Gate

Before synthesizing, identify anything in the research that **directly contradicts** or significantly qualifies a claim the video makes.

If you find challenges: surface them for approval before including them.

> "I found [N] points where community research contradicts or qualifies something the video says. Here they are, tell me which ones to include:
>
> **Challenge 1**: The video claims [X]. Reddit's r/[subreddit] and [GitHub repo] suggest [Y]. Include this in the guide?
> **Challenge 2**: ...

Wait for the user's response. Only include approved challenges in the final document. Mark them with `[Challenges video - approved]`.

If no meaningful challenges are found: proceed without interrupting.

---

## Step 6: Synthesize the Knowledge Guide

Announce: "Writing the knowledge guide..."

Write the full guide in the format the user chose (A or D, see `references/annex.md`). Respect the word count targets from Step 4. Every section should feel complete, don't truncate or summarize away important detail from the video.

**Labeling rules (critical):**
- Content from the video (spoken): presented as fact, no label needed
- Content from the video's frames (visual-only, when Step 2.5 ran): labeled `> **[From video frames]**` in a blockquote, with `t=MM:SS` provenance. See the provenance rules in `references/video-pipeline.md`
- Content from Reddit/GitHub/web research: labeled `> **[Added by research]**` in a blockquote
- Approved challenges: labeled `> **[Challenges video - approved]**`
- Claude's own synthesis/mental models: labeled `> **[Claude's note]**`

**Non-negotiable research requirements for the final guide:**
1. Every `[Added by research]` block must name at least one specific source (repo, thread, paper, tool, not "the community generally...")
2. At least one section must address what the video missed or didn't go deep enough on
3. If a contradiction was found and approved in Step 5, it must appear with full context, not just a one-line mention
4. The guide must contain at least 2-3 concrete external artifacts the reader can act on (repos to check, papers to read, tools to try)

---

## Step 7: Save and Report

Save the guide as: `[video-slug]-deep-dive.md` in the current working directory.

The video slug is derived from the video title: lowercase, spaces to hyphens, strip special characters. Example: "Building AI Agents with Claude" becomes `building-ai-agents-with-claude-deep-dive.md`

After saving, report:
```
Knowledge guide saved: /path/to/[video-slug]-deep-dive.md
  Format: [A or D]
  Analysis mode: [Transcript only | Transcript + Video]
  Research depth: [Light/Standard/Deep]
  Frames read: [N frames across M batches]   (only if video analysis ran)
  Sources consulted: [N Reddit threads, N GitHub repos, N web articles]
  Word count: ~[N]
```
