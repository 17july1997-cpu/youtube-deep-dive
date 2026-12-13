#!/usr/bin/env python3
"""
frames.py: video frame extraction engine for youtube-deep-dive.

Clean-room reimplementation informed by bradautomates/claude-video (MIT). See
ATTRIBUTION.md. Stdlib only, plus ffmpeg/ffprobe on PATH. No PIL, no numpy.

Pipeline: probe -> extract (scene | keyframe | uniform state machine) ->
perceptual dedup -> even TEMPORAL downsample to budget -> emit manifest.

Every extracted frame carries a normalized timestamp (seconds from content
start, rendered as MM:SS). Rotation is auto-applied by ffmpeg on decode.

CLI:
  python3 frames.py VIDEO --out DIR [--detail balanced|efficient|token-burner]
      [--start MM:SS] [--end MM:SS] [--resolution 512] [--max-frames N]
      [--no-dedup] [--json]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys

# --- Tunables (mirrors of the upstream constants, kept explicit) -------------
SCENE_THRESHOLD = 0.20      # ffmpeg scene score above which a cut is counted
SCENE_MIN_SHOTS = 8         # fewer distinct shots => treat as "static" content
SCENE_CANDIDATE_CAP = 3000  # hard ceiling on candidate JPEGs written to disk
DEDUP_THRESHOLD = 2.0       # mean-abs 0-255 diff below which frames are dupes
THUMB = 16                  # dedup thumbnail edge (16x16 grayscale)
MAX_FPS = 2.0               # never sample faster than this
DEFAULT_RES = 512           # default frame width in px
MAX_RES = 1920              # hard ceiling on --resolution
HARD_FRAME_CAP = 300        # absolute max frames regardless of detail/budget
WARN_FRAMES = 250           # soft warning threshold (token-burner)
MIN_FREE_BYTES = 200 * 1024 * 1024   # refuse to run with < 200MB free on out dir
DEFAULT_TIMEOUT = 300       # per-ffmpeg-call timeout (seconds)

DETAIL_CAPS = {"efficient": 50, "balanced": 100, "token-burner": HARD_FRAME_CAP}

# accepts signed decimals and scientific notation
_SHOWINFO_PTS = re.compile(r"pts_time:([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)")
# anchored to the whole basename so _clear() never touches foreign files
_FRAME_NUM = re.compile(r"^frame_(\d+)\.jpg$")
_TMP_NUM = re.compile(r"^\.tmp_\d{5}\.jpg$")  # our renumber scratch, exact shape


class FrameError(RuntimeError):
    pass


# --- small helpers -----------------------------------------------------------

def _run(cmd, timeout=DEFAULT_TIMEOUT, binary=False):
    """Run a subprocess with a hard timeout. Converts tool/timeout failures into
    FrameError so callers never see a raw subprocess exception."""
    try:
        return subprocess.run(
            cmd, capture_output=True, text=not binary, timeout=timeout, check=False
        )
    except FileNotFoundError as e:
        raise FrameError(f"required tool not found: {cmd[0]}") from e
    except subprocess.TimeoutExpired as e:
        raise FrameError(f"ffmpeg timed out after {timeout}s: {' '.join(cmd[:3])}...") from e


def parse_timecode(tc):
    """Accept SS, MM:SS, or HH:MM:SS (also plain float seconds). Returns float or None."""
    if tc is None:
        return None
    tc = str(tc).strip()
    if tc == "":
        return None
    if ":" not in tc:
        return float(tc)
    parts = [float(p) for p in tc.split(":")]
    sec = 0.0
    for p in parts:
        sec = sec * 60 + p
    return sec


def fmt_ts(seconds):
    """Seconds -> MM:SS (or HH:MM:SS past an hour)."""
    seconds = max(0, int(round(seconds)))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def scale_filter(res):
    """Even-width scale preserving aspect. -2 keeps height divisible by 2."""
    res = max(64, min(int(res), MAX_RES))
    return f"scale={res}:-2:flags=bilinear"


# --- probe -------------------------------------------------------------------

def probe(path):
    """Return {duration, start_time, avg_fps}. Rotation is handled by ffmpeg
    autorotate on decode, so callers get upright frames without extra work."""
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=avg_frame_rate,start_time:format=duration",
        "-of", "json", path,
    ]
    cp = _run(cmd, timeout=60)
    if cp.returncode != 0:
        raise FrameError(f"ffprobe failed: {cp.stderr.strip()[:300]}")
    data = json.loads(cp.stdout or "{}")
    stream = (data.get("streams") or [{}])[0]
    fmt = data.get("format") or {}
    duration = float(fmt.get("duration") or 0.0)
    start_time = float(stream.get("start_time") or 0.0)
    afr = stream.get("avg_frame_rate") or "0/0"
    try:
        num, den = afr.split("/")
        avg_fps = (float(num) / float(den)) if float(den) else 0.0
    except (ValueError, ZeroDivisionError):
        avg_fps = 0.0
    if duration <= 0:
        raise FrameError("could not determine video duration (0 or missing)")
    return {"duration": duration, "start_time": start_time, "avg_fps": avg_fps}


def frame_dims(path):
    """Actual pixel dimensions of an image file (for honest token estimates)."""
    cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0",
           "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", path]
    cp = _run(cmd, timeout=30)
    try:
        w, h = cp.stdout.strip().split("x")
        return int(w), int(h)
    except (ValueError, AttributeError):
        return None


# --- budget ------------------------------------------------------------------

def frame_budget(duration, max_frames, focus=False):
    """Target frame count. Scales with duration so the whole clip is represented,
    capped by max_frames."""
    d = duration
    if focus:
        if d <= 5:
            target = max(10, round(d * 6))
        elif d <= 15:
            target = max(30, round(d * 4))
        elif d <= 30:
            target = 60
        elif d <= 60:
            target = 80
        else:
            target = max_frames
    else:
        if d <= 30:
            target = max(12, round(d))
        elif d <= 60:
            target = 40
        elif d <= 180:
            target = 60
        elif d <= 600:
            target = 80
        else:
            target = max_frames
    return max(1, min(int(target), max_frames))


# --- extraction primitives ---------------------------------------------------

def _collect(out_dir):
    """Frame paths sorted by NUMERIC suffix (frame_10000 sorts after frame_9999)."""
    items = []
    for f in os.listdir(out_dir):
        m = _FRAME_NUM.match(f)
        if m:
            items.append((int(m.group(1)), os.path.join(out_dir, f)))
    return [p for _, p in sorted(items)]


def _pair(paths, times, offset, dur):
    """Zip paths to timestamps. If showinfo gave one pts per frame, use them
    (plus the clip offset). On any count mismatch, fall back to an even grid so
    a single missed match cannot shift every later pairing."""
    if len(times) == len(paths):
        return [(p, times[i] + offset) for i, p in enumerate(paths)]
    n = len(paths)
    span = dur if dur else 0.0
    return [(p, offset + (span * i / (n - 1) if (span and n > 1) else 0.0))
            for i, p in enumerate(paths)]


def _clear(out_dir):
    for p in _collect(out_dir):
        _safe_unlink(p)
    for f in os.listdir(out_dir):  # also clear our own renumber scratch files
        if _TMP_NUM.match(f):
            _safe_unlink(os.path.join(out_dir, f))


def extract_scene(path, out_dir, res, start, dur, timeout):
    """Scene-cut frames: first frame plus every scene score > threshold, bounded
    by SCENE_CANDIDATE_CAP so a pathological high-motion video cannot flood disk.
    On such videos the cap biases toward earlier content; the duration cap keeps
    inputs to <=2h upstream. Caller downsamples to the real budget."""
    vf = (f"select='eq(n\\,0)+gt(scene\\,{SCENE_THRESHOLD})',"
          f"{scale_filter(res)},showinfo")
    cmd = ["ffmpeg", "-hide_banner", "-y"]
    if start:
        cmd += ["-ss", str(start)]
    cmd += ["-i", path]
    if dur:
        cmd += ["-t", str(dur)]
    cmd += ["-vf", vf, "-fps_mode", "vfr", "-frame_pts", "0",
            "-frames:v", str(SCENE_CANDIDATE_CAP),
            os.path.join(out_dir, "frame_%05d.jpg")]
    cp = _run(cmd, timeout=timeout)
    if cp.returncode != 0 and not _collect(out_dir):
        raise FrameError(f"scene extraction failed: {cp.stderr.strip()[-300:]}")
    times = [float(m) for m in _SHOWINFO_PTS.findall(cp.stderr)]
    return _pair(_collect(out_dir), times, start or 0.0, dur)


def extract_keyframes(path, out_dir, res, start, dur, timeout):
    """Cheapest tier: decode only I-frames (encoder keyframes). Lower coverage:
    keyframe cadence follows GOP structure, not semantic importance."""
    vf = f"{scale_filter(res)},showinfo"
    cmd = ["ffmpeg", "-hide_banner", "-y", "-skip_frame", "nokey"]
    if start:
        cmd += ["-ss", str(start)]
    cmd += ["-i", path]
    if dur:
        cmd += ["-t", str(dur)]
    cmd += ["-vf", vf, "-fps_mode", "vfr", "-frame_pts", "0",
            "-frames:v", str(SCENE_CANDIDATE_CAP),
            os.path.join(out_dir, "frame_%05d.jpg")]
    cp = _run(cmd, timeout=timeout)
    if cp.returncode != 0 and not _collect(out_dir):
        raise FrameError(f"keyframe extraction failed: {cp.stderr.strip()[-300:]}")
    times = [float(m) for m in _SHOWINFO_PTS.findall(cp.stderr)]
    return _pair(_collect(out_dir), times, start or 0.0, dur)


def extract_uniform(path, out_dir, res, start, dur, n, timeout):
    """Even grid of up to n frames across the clip. n is reconciled with MAX_FPS
    so the manifest count is honest (a 1s clip cannot yield 10 frames at 2 fps)."""
    span = dur if dur else 0.0
    if span > 0:
        feasible = max(1, int(span * MAX_FPS))  # 2 fps over 1s => 2 frames, not 3
        n = min(int(n), feasible)
        fps = min(MAX_FPS, max(n / span, 1e-6))
    else:
        fps = 1.0
    vf = f"fps={fps:.6f},{scale_filter(res)},showinfo"
    cmd = ["ffmpeg", "-hide_banner", "-y"]
    if start:
        cmd += ["-ss", str(start)]
    cmd += ["-i", path]
    if dur:
        cmd += ["-t", str(dur)]
    cmd += ["-vf", vf, "-frames:v", str(int(n)), "-fps_mode", "vfr",
            os.path.join(out_dir, "frame_%05d.jpg")]
    cp = _run(cmd, timeout=timeout)
    if cp.returncode != 0 and not _collect(out_dir):
        raise FrameError(f"uniform extraction failed: {cp.stderr.strip()[-300:]}")
    times = [float(m) for m in _SHOWINFO_PTS.findall(cp.stderr)]
    return _pair(_collect(out_dir), times, start or 0.0, dur)


# --- dedup + downsample ------------------------------------------------------

def _renumber_contiguous(paths, out_dir):
    """Rename to a gap-free frame_00001.jpg sequence (dedup pass needs this)."""
    tmp = []
    for i, p in enumerate(paths, 1):
        t = os.path.join(out_dir, f".tmp_{i:05d}.jpg")
        os.rename(p, t)
        tmp.append((t, i))
    final = []
    for t, i in tmp:
        f = os.path.join(out_dir, f"frame_{i:05d}.jpg")
        os.rename(t, f)
        final.append(f)
    return final


def dedupe_perceptual(pairs, out_dir, threshold=DEDUP_THRESHOLD):
    """Drop near-identical consecutive frames. One ffmpeg pass turns the frame
    sequence into 16x16 grayscale thumbs; greedily keep a frame only if its
    mean-abs pixel diff from the last kept frame exceeds threshold. Dropped
    frames are unlinked so disk matches the manifest."""
    if len(pairs) <= 1:
        return pairs
    seq = _renumber_contiguous([p for p, _ in pairs], out_dir)
    times = [t for _, t in pairs]
    cmd = ["ffmpeg", "-hide_banner", "-y", "-start_number", "1",
           "-i", os.path.join(out_dir, "frame_%05d.jpg"),
           "-vf", f"scale={THUMB}:{THUMB},format=gray",
           "-f", "rawvideo", "-"]
    cp = _run(cmd, timeout=DEFAULT_TIMEOUT, binary=True)
    raw = cp.stdout or b""
    size = THUMB * THUMB
    if len(raw) < size * len(seq):
        return list(zip(seq, times))  # fail open: keep everything
    thumbs = [raw[i * size:(i + 1) * size] for i in range(len(seq))]

    kept = [0]
    last = thumbs[0]
    for i in range(1, len(seq)):
        cur = thumbs[i]
        diff = sum(abs(a - b) for a, b in zip(last, cur)) / size
        if diff >= threshold:
            kept.append(i)
            last = cur
    kept_set = set(kept)
    for i in range(len(seq)):
        if i not in kept_set:
            _safe_unlink(seq[i])
    return [(seq[i], times[i]) for i in kept]


def downsample_even(pairs, n):
    """Reduce to n frames spread evenly across TIME (nearest frame to each point
    on an even time grid), preserving temporal coverage even when scene cuts
    cluster. Keeps first and last."""
    if len(pairs) <= n:
        return pairs
    pairs = sorted(pairs, key=lambda pt: pt[1])
    if n == 1:
        return [pairs[0]]
    t0, t1 = pairs[0][1], pairs[-1][1]
    if t1 <= t0:  # degenerate: all same timestamp, fall back to even index
        step = (len(pairs) - 1) / (n - 1)
        idx = sorted({int(round(i * step)) for i in range(n)})
        return [pairs[i] for i in idx]
    targets = [t0 + (t1 - t0) * i / (n - 1) for i in range(n)]
    used, chosen = set(), []
    for tt in targets:
        best, best_d = None, None
        for k, (_, t) in enumerate(pairs):
            if k in used:
                continue
            d = abs(t - tt)
            if best_d is None or d < best_d:
                best_d, best = d, k
        if best is not None:
            used.add(best)
            chosen.append(pairs[best])
    chosen.sort(key=lambda pt: pt[1])
    return chosen


# --- state machine -----------------------------------------------------------

def extract(path, out_dir, detail="balanced", start=None, end=None,
            resolution=DEFAULT_RES, max_frames=None, dedup=True,
            timeout=DEFAULT_TIMEOUT):
    """Top-level: run the extraction state machine and return a manifest dict."""
    os.makedirs(out_dir, exist_ok=True)
    if shutil.disk_usage(out_dir).free < MIN_FREE_BYTES:
        raise FrameError("less than 200MB free on output volume; refusing to run")
    if detail not in DETAIL_CAPS:
        raise FrameError(f"unknown detail '{detail}' (use {list(DETAIL_CAPS)})")
    if max_frames is not None and int(max_frames) <= 0:
        raise FrameError("--max-frames must be positive")

    meta = probe(path)
    duration = meta["duration"]
    s = parse_timecode(start)
    e = parse_timecode(end)
    focus = s is not None or e is not None
    s = s or 0.0
    e = e if e is not None else duration
    if e <= s:
        raise FrameError(f"--end ({e}) must be after --start ({s})")
    clip = max(0.1, e - s)

    _clear(out_dir)  # never mix in stale frames (validation already passed)

    cap = DETAIL_CAPS[detail]
    if max_frames:
        cap = min(cap, int(max_frames))
    cap = min(cap, HARD_FRAME_CAP)
    target = frame_budget(clip, cap, focus=focus)

    strategy = detail
    if detail == "efficient":
        pairs = extract_keyframes(path, out_dir, resolution, s, clip, timeout)
        if len(pairs) < 4:
            _clear(out_dir)
            pairs = extract_uniform(path, out_dir, resolution, s, clip, target, timeout)
            strategy = "efficient->uniform"
    else:  # balanced / token-burner
        pairs = extract_scene(path, out_dir, resolution, s, clip, timeout)
        if len(pairs) < SCENE_MIN_SHOTS:
            _clear(out_dir)
            pairs = extract_uniform(path, out_dir, resolution, s, clip, target, timeout)
            strategy = f"{detail}->uniform(static)"

    if dedup:
        pairs = dedupe_perceptual(pairs, out_dir)

    if len(pairs) > target:
        kept = downsample_even(pairs, target)
        kept_paths = {p for p, _ in kept}
        for p, _ in pairs:
            if p not in kept_paths:
                _safe_unlink(p)
        pairs = kept

    if not pairs:
        raise FrameError("extraction produced no frames (unreadable or empty video)")

    pairs = sorted(pairs, key=lambda pt: pt[1])
    resolved_res = max(64, min(int(resolution), MAX_RES))
    frames = [{"path": os.path.abspath(p), "t": round(t, 2), "mmss": fmt_ts(t)}
              for p, t in pairs]
    return {
        "video": os.path.abspath(path),
        "duration": round(duration, 2),
        "detail": detail,
        "strategy": strategy,
        "resolution": resolved_res,
        "focus": {"start": s, "end": e} if focus else None,
        "target": target,
        "count": len(frames),
        "deduped": dedup,
        "warn_frame_count": len(frames) > WARN_FRAMES,
        "frames": frames,
    }


def _safe_unlink(p):
    try:
        os.unlink(p)
    except OSError:
        pass


# --- CLI ---------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description="Extract representative video frames.")
    ap.add_argument("video", help="path to a local video file")
    ap.add_argument("--out", required=True, help="output directory for frames")
    ap.add_argument("--detail", default="balanced",
                    choices=["efficient", "balanced", "token-burner"])
    ap.add_argument("--start", help="clip start (MM:SS)")
    ap.add_argument("--end", help="clip end (MM:SS)")
    ap.add_argument("--resolution", type=int, default=DEFAULT_RES)
    ap.add_argument("--max-frames", type=int, default=None)
    ap.add_argument("--no-dedup", action="store_true")
    ap.add_argument("--json", action="store_true", help="print manifest JSON")
    args = ap.parse_args(argv)

    if not os.path.isfile(args.video):
        print(f"error: no such file: {args.video}", file=sys.stderr)
        return 2
    try:
        manifest = extract(
            args.video, args.out, detail=args.detail, start=args.start,
            end=args.end, resolution=args.resolution, max_frames=args.max_frames,
            dedup=not args.no_dedup,
        )
    except FrameError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(manifest, indent=2))
    else:
        print(f"{manifest['count']} frames via {manifest['strategy']} "
              f"(target {manifest['target']}, {manifest['duration']}s)")
        for fr in manifest["frames"]:
            print(f"  t={fr['mmss']}  {fr['path']}")
        if manifest["warn_frame_count"]:
            print(f"warning: {manifest['count']} frames is a large image-token load",
                  file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
