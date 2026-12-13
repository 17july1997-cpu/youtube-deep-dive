#!/usr/bin/env python3
"""
visual_pass.py: acquire + orchestrate the visual extraction pass.

Given a YouTube URL (or local file), this:
  1. validates the source (one canonical YouTube video ID, no channels/playlists),
  2. validates all numeric/time arguments BEFORE any network work,
  3. checks duration against a cap before downloading (or bounds the download
     with --download-sections when a focus window is given),
  4. downloads a bounded copy with yt-dlp (size/format/timeout/retry limits),
  5. extracts representative frames via frames.py,
  6. enforces a per-run image-token budget from MEASURED frame dimensions,
  7. emits a manifest of t=MM:SS frame paths for Claude to Read,
  8. deletes the heavy video immediately and cleans up on any failure.

Frames are LEFT on disk after success so Claude can Read them. The printed
manifest includes `workdir`; the skill deletes it once the frames are read
(--cleanup WORKDIR), or pass --keep-artifacts to retain.

Clean-room reimplementation informed by bradautomates/claude-video (MIT). See
ATTRIBUTION.md.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import frames as framelib  # noqa: E402

# --- limits ------------------------------------------------------------------
YT_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com",
            "music.youtube.com", "youtu.be"}
MAX_DURATION_S = 7200          # 2h; longer => refuse, suggest --start/--end
MAX_FILESIZE = "600M"          # yt-dlp --max-filesize
DL_TIMEOUT = 900               # download subprocess timeout (s)
META_TIMEOUT = 90              # metadata probe timeout (s)
DEFAULT_MAX_IMAGE_TOKENS = 30000   # per-run budget; override to exceed
TOKENS_PER_PIXEL = 1 / 750     # Anthropic w*h/750; provisional, measure to confirm
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
MARKER = ".ytdd_marker"
_PATH_ID_PREFIXES = {"shorts", "embed", "live", "v"}


class VisualError(RuntimeError):
    pass


def _run(cmd, timeout):
    """Run without a shell. cmd is always an argument list, so URLs and browser
    names cannot inject shell syntax."""
    try:
        return subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout, check=False)
    except FileNotFoundError as e:
        raise VisualError(f"required tool not found: {cmd[0]}") from e
    except subprocess.TimeoutExpired as e:
        raise VisualError(f"'{cmd[0]}' timed out after {timeout}s") from e


# --- preflight ---------------------------------------------------------------

INSTALL_HINTS = {
    "Darwin": "brew install {pkgs}",
    "Linux": "sudo apt install {pkgs}   (or your distro's package manager)",
    "Windows": "winget install {pkgs}   (or scoop install {pkgs})",
}


def preflight(need_ytdlp=True):
    """Check required tools are on PATH. On a miss, raise with platform-specific
    MANUAL install instructions. Never installs anything itself."""
    required = ["ffmpeg", "ffprobe"] + (["yt-dlp"] if need_ytdlp else [])
    missing = [t for t in required if not shutil.which(t)]
    if not missing:
        return
    system = platform.system()
    pkgs = " ".join("ffmpeg" if m in ("ffmpeg", "ffprobe") else m
                    for m in dict.fromkeys(missing))
    hint = INSTALL_HINTS.get(system, "install: {pkgs}").format(pkgs=pkgs)
    raise VisualError(
        f"missing required tool(s): {', '.join(missing)}. "
        f"Install manually, then re-run. Suggested: {hint}")


# --- source validation -------------------------------------------------------

def _video_id(parsed, qs):
    """Extract exactly one canonical 11-char video ID, or None. Rejects
    multi-ID URLs, channel/search/feed paths, and stray `v` params."""
    host = (parsed.hostname or "").lower()
    parts = [p for p in parsed.path.split("/") if p]
    if host == "youtu.be":
        cand = parts[0] if len(parts) == 1 else None
        if cand and "v" in qs and (len(qs["v"]) != 1 or qs["v"][0] != cand):
            return None  # ambiguous: path id conflicts with (or has many) ?v= ids
    elif "v" in qs:
        # only a real watch path, and only a single v value
        if parsed.path.rstrip("/") not in ("/watch", "") or len(qs["v"]) != 1:
            return None
        cand = qs["v"][0]
    else:
        cand = parts[1] if len(parts) == 2 and parts[0] in _PATH_ID_PREFIXES else None
    return cand if cand and VIDEO_ID_RE.match(cand) else None


def classify_source(src):
    """Return ('local', path) or ('youtube', canonical_watch_url). Rejects
    non-YouTube hosts, playlists, channels, search, and feed URLs by requiring
    exactly one canonical 11-char video ID."""
    if os.path.isfile(src):
        return "local", os.path.abspath(src)
    parsed = urllib.parse.urlparse(src)
    if parsed.scheme not in ("http", "https"):
        raise VisualError(f"not a local file and not an http(s) URL: {src}")
    host = (parsed.hostname or "").lower()
    if host not in YT_HOSTS:
        raise VisualError(f"unsupported host '{host}'. This skill handles YouTube only.")
    qs = urllib.parse.parse_qs(parsed.query)
    vid = _video_id(parsed, qs)
    if not vid:
        raise VisualError(
            "could not read a single YouTube video ID from the URL "
            "(channels, searches, and playlists are not supported).")
    return "youtube", f"https://www.youtube.com/watch?v={vid}"


# --- acquire -----------------------------------------------------------------

def probe_duration(url, cookies=None):
    """Duration in seconds, or 0.0 if unknown/live/unavailable."""
    cmd = ["yt-dlp", "--no-playlist", "--skip-download", "--print", "%(duration)s", url]
    if cookies:
        cmd[1:1] = ["--cookies-from-browser", cookies]
    cp = _run(cmd, META_TIMEOUT)
    if cp.returncode != 0:
        raise VisualError(f"could not read video metadata: {cp.stderr.strip()[-300:]}")
    lines = [ln for ln in cp.stdout.splitlines() if ln.strip()]
    if not lines or lines[0] in ("NA", "None"):
        return 0.0
    try:
        d = float(lines[0])
        return d if d > 0 else 0.0
    except ValueError:
        return 0.0


def download(url, workdir, res, cookies=None, section=None):
    """Download a bounded copy. When `section` (start, end) is given, only that
    range is fetched via --download-sections. Returns the local video path."""
    height = 720
    fmt = f"bv*[height<={height}][ext=mp4]+ba/b[height<={height}]/b"
    out = os.path.join(workdir, "video.%(ext)s")
    cmd = ["yt-dlp", "--no-playlist", "--no-part",
           "-f", fmt, "--max-filesize", MAX_FILESIZE,
           "--retries", "3", "--fragment-retries", "3",
           "--socket-timeout", "30", "-o", out]
    if section:
        cmd += ["--download-sections", f"*{section[0]}-{section[1]}",
                "--force-keyframes-at-cuts"]
    if cookies:
        cmd += ["--cookies-from-browser", cookies]
    cmd += [url]
    cp = _run(cmd, DL_TIMEOUT)
    if cp.returncode != 0:
        raise VisualError(f"download failed: {cp.stderr.strip()[-300:]}")
    vids = [os.path.join(workdir, f) for f in os.listdir(workdir)
            if f.startswith("video.")]
    if not vids:
        raise VisualError("download reported success but no video file was written "
                          "(possibly exceeded max filesize)")
    return vids[0]


# --- token estimate ----------------------------------------------------------

def _estimate_tokens(count, width, height):
    """Per-run image-token estimate from MEASURED frame dimensions (provisional
    Anthropic w*h/750). Codex flagged an assumed 16:9 as unsafe for portrait."""
    return int(round(count * width * height * TOKENS_PER_PIXEL))


# --- orchestrate -------------------------------------------------------------

def run(src, detail="balanced", start=None, end=None, resolution=None,
        max_frames=None, cookies=None, keep=False,
        token_budget=DEFAULT_MAX_IMAGE_TOKENS, allow_overrun=False):
    # validate everything BEFORE any probe/download
    s = framelib.parse_timecode(start)
    e = framelib.parse_timecode(end)
    if (s is not None and s < 0) or (e is not None and e < 0):
        raise VisualError("timecodes must be non-negative")
    if s is not None and e is not None and e <= s:
        raise VisualError("--end must be after --start")
    if max_frames is not None and int(max_frames) <= 0:
        raise VisualError("--max-frames must be positive")
    if int(token_budget) <= 0:
        raise VisualError("--token-budget must be positive")
    if detail not in framelib.DETAIL_CAPS:
        raise VisualError(f"unknown detail '{detail}' (use {list(framelib.DETAIL_CAPS)})")
    resolution = resolution or framelib.DEFAULT_RES
    if not (64 <= int(resolution) <= framelib.MAX_RES):
        raise VisualError(f"--resolution must be 64..{framelib.MAX_RES}")

    kind, resolved = classify_source(src)
    preflight(need_ytdlp=(kind == "youtube"))
    focused = s is not None or e is not None

    workdir = tempfile.mkdtemp(prefix="ytdd_visual_")
    open(os.path.join(workdir, MARKER), "w").close()
    frames_dir = os.path.join(workdir, "frames")
    os.makedirs(frames_dir, exist_ok=True)
    try:
        offset = s or 0.0
        did_section = False
        if kind == "youtube":
            duration = probe_duration(resolved, cookies=cookies)
            if focused:
                # the focus window itself must be bounded by the duration cap
                s0 = s or 0.0  # start may be None (end-only focus)
                if e is not None:
                    win = e - s0
                elif duration > 0:
                    win = duration - s0
                else:
                    raise VisualError(
                        "cannot bound a start-only focus on a video of unknown "
                        "duration; provide --end to bound the segment.")
                if win > MAX_DURATION_S:
                    raise VisualError(
                        f"focus window is {int(win)}s (> {MAX_DURATION_S}s cap); "
                        f"narrow --start/--end.")
                sec_end = end if end is not None else str(duration)
                sec = (start if start is not None else "0", sec_end)
                video_path = download(resolved, workdir, resolution,
                                      cookies=cookies, section=sec)
                did_section = True  # clip is 0-based; restore real time via offset
                ex_start, ex_end = None, None
            else:
                if duration <= 0:
                    raise VisualError(
                        "could not determine video duration (live or unavailable). "
                        "Re-run with --start/--end to bound the segment.")
                if duration > MAX_DURATION_S:
                    raise VisualError(
                        f"video is {int(duration)}s (> {MAX_DURATION_S}s cap). "
                        f"Re-run with --start/--end to focus on a segment.")
                video_path = download(resolved, workdir, resolution, cookies=cookies)
                ex_start, ex_end = None, None
        else:
            video_path = resolved
            ex_start, ex_end = start, end  # local: extractor applies the window

        manifest = framelib.extract(
            video_path, frames_dir, detail=detail, start=ex_start, end=ex_end,
            resolution=resolution, max_frames=max_frames, dedup=True)

        if did_section:
            for fr in manifest["frames"]:
                fr["t"] = round(fr["t"] + offset, 2)
                fr["mmss"] = framelib.fmt_ts(fr["t"])
            manifest["focus"] = {"start": s, "end": e if e is not None else None}

        # per-run image-token budget from measured dimensions
        dims = framelib.frame_dims(manifest["frames"][0]["path"]) if manifest["frames"] else None
        # if probing dims fails, assume portrait 9:16 (tallest common shape) so
        # the budget over-estimates rather than underestimating a portrait video
        w, h = dims if dims else (manifest["resolution"],
                                  round(manifest["resolution"] * 16 / 9))
        est = _estimate_tokens(manifest["count"], w, h)
        manifest["est_image_tokens"] = est
        manifest["frame_dims"] = {"w": w, "h": h}
        manifest["token_budget"] = token_budget
        if est > token_budget and not allow_overrun:
            raise VisualError(
                f"estimated {est} image tokens exceeds budget {token_budget}. "
                f"Lower --resolution/--max-frames, narrow --start/--end, or pass "
                f"--allow-token-overrun to proceed.")

        if kind == "youtube" and not keep:
            framelib._safe_unlink(video_path)

        manifest["workdir"] = workdir
        manifest["frames_dir"] = frames_dir
        manifest["source"] = resolved
        manifest["cleanup_hint"] = f"delete {workdir} after reading the frames"
        return manifest
    except BaseException:
        if not keep:
            shutil.rmtree(workdir, ignore_errors=True)
        raise


def cleanup(workdir):
    """Remove a workdir once frames have been read. Guarded by real-path
    containment in the temp base AND a marker file this program wrote."""
    wd = os.path.realpath(workdir)
    base = os.path.realpath(tempfile.gettempdir())
    if not os.path.basename(wd).startswith("ytdd_visual_"):
        raise VisualError("refusing to clean a dir not created by visual_pass")
    try:
        if os.path.commonpath([base, wd]) != base:
            raise VisualError("refusing to clean a dir outside the temp base")
    except ValueError as ex:
        raise VisualError("refusing to clean a dir outside the temp base") from ex
    if not os.path.isfile(os.path.join(wd, MARKER)):
        raise VisualError("no visual_pass marker present; refusing to delete")
    shutil.rmtree(wd, ignore_errors=True)


# --- CLI ---------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description="Acquire a video and extract frames for Claude to Read.")
    ap.add_argument("source", help="YouTube URL or local video path (or a workdir with --cleanup)")
    ap.add_argument("--detail", default="balanced",
                    choices=["efficient", "balanced", "token-burner"])
    ap.add_argument("--start", help="clip start (MM:SS)")
    ap.add_argument("--end", help="clip end (MM:SS)")
    ap.add_argument("--resolution", type=int, default=None)
    ap.add_argument("--max-frames", type=int, default=None)
    ap.add_argument("--cookies", default=None,
                    help="browser name for --cookies-from-browser (opt-in only)")
    ap.add_argument("--keep-artifacts", action="store_true")
    ap.add_argument("--token-budget", type=int, default=DEFAULT_MAX_IMAGE_TOKENS)
    ap.add_argument("--allow-token-overrun", action="store_true")
    ap.add_argument("--cleanup", action="store_true",
                    help="treat SOURCE as a workdir and delete it, then exit")
    ap.add_argument("--preflight", action="store_true",
                    help="check required tools are installed, then exit")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.preflight:
        try:
            preflight(need_ytdlp=True)
            print("preflight ok: ffmpeg, ffprobe, yt-dlp all found")
            return 0
        except VisualError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1

    if args.cleanup:
        try:
            cleanup(args.source)
            print(f"cleaned {args.source}")
            return 0
        except VisualError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1

    try:
        manifest = run(
            args.source, detail=args.detail, start=args.start, end=args.end,
            resolution=args.resolution, max_frames=args.max_frames,
            cookies=args.cookies, keep=args.keep_artifacts,
            token_budget=args.token_budget, allow_overrun=args.allow_token_overrun)
    except (VisualError, framelib.FrameError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(manifest, indent=2))
    else:
        print(f"{manifest['count']} frames via {manifest['strategy']} "
              f"(~{manifest['est_image_tokens']} image tokens, budget {manifest['token_budget']})")
        for fr in manifest["frames"]:
            print(f"  t={fr['mmss']}  {fr['path']}")
        print(f"\nRead these frames, then: {manifest['cleanup_hint']}")
        if manifest["warn_frame_count"]:
            print(f"warning: {manifest['count']} frames is a large image-token load",
                  file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
