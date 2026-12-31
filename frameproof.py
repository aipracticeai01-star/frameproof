#!/usr/bin/env python3
"""Read-only, bounded QA for generated and edited video exports."""
import argparse
import hashlib
import json
import math
import shutil
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

VERSION = "0.1.0"
WIDTH, HEIGHT = 96, 54
PIXELS = WIDTH * HEIGHT

def run(args, timeout):
    return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=timeout, check=True).stdout

def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def analyze(frames):
    black, frozen, differences = [], [], []
    for i, frame in enumerate(frames):
        if sum(x <= 12 for x in frame) / PIXELS >= 0.97:
            black.append(i)
        if i:
            mae = sum(abs(x-y) for x,y in zip(frame, frames[i-1])) / PIXELS
            differences.append(round(mae, 3))
            if mae <= 0.5:
                frozen.append(i)
    return black, frozen, differences

def inspect(path, *, duration=None, tolerance=0.1, size=None, codec=None,
            pixel_format=None, expected_hash=None, audio="any", samples=24,
            full_decode=False, timeout=60):
    path = Path(path).resolve(strict=True)
    if not path.is_file():
        raise ValueError("input must be a regular file")
    if not all(shutil.which(x) for x in ("ffmpeg", "ffprobe")):
        raise RuntimeError("FFmpeg and ffprobe must be on PATH")
    if not 2 <= samples <= 120 or timeout <= 0 or tolerance < 0:
        raise ValueError("invalid samples, timeout, or tolerance")
    report = {"schema": 1, "version": VERSION, "checks": [], "warnings": [],
              "artistic_review_required": True}
    def check(name, passed, **data):
        report["checks"].append({"name": name, "pass": bool(passed), **data})
    payload = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                              "-of", "json", str(path)], timeout))
    streams = payload.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if video is None:
        check("video_stream", False)
        report["status"] = "FAIL"
        return report
    check("video_stream", True)
    seconds = float(video.get("duration") if video.get("duration") not in (None, "N/A")
                    else payload.get("format", {}).get("duration", "nan"))
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("video duration is unavailable")
    try:
        fps = float(Fraction(video.get("avg_frame_rate", "0/1")))
    except (ValueError, ZeroDivisionError):
        fps = None
    tracks = sum(s.get("codec_type") == "audio" for s in streams)
    dimensions = [video["width"], video["height"]]
    report["media"] = {"duration_seconds": seconds, "dimensions": dimensions, "fps": fps,
                       "codec": video["codec_name"], "pixel_format": video.get("pix_fmt"),
                       "audio_tracks": tracks, "bytes": path.stat().st_size,
                       "sha256": sha256(path)}
    if duration is not None:
        check("duration", abs(seconds-duration) <= tolerance, expected=duration, actual=seconds)
    if size is not None:
        check("dimensions", dimensions == list(size), expected=list(size), actual=dimensions)
    if codec is not None:
        check("codec", video["codec_name"] == codec, expected=codec, actual=video["codec_name"])
    if pixel_format is not None:
        check("pixel_format", video.get("pix_fmt") == pixel_format,
              expected=pixel_format, actual=video.get("pix_fmt"))
    if expected_hash is not None:
        check("sha256", report["media"]["sha256"] == expected_hash.lower(), expected=expected_hash)
    if audio != "any":
        check("audio_policy", (tracks > 0) == (audio == "required"), tracks=tracks, policy=audio)
    # Independent evenly spaced seeks avoid decoding and keeping hours of frames in RAM.
    # This is intentionally a screen, not proof of every frame.
    times = [seconds * i / samples for i in range(samples)]
    frames, observed = [], []
    for t in times:
        raw = run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-threads", "1",
                   "-ss", f"{t:.6f}", "-i", str(path), "-map", f"0:{video['index']}",
                   "-frames:v", "1", "-vf", f"scale={WIDTH}:{HEIGHT}:flags=area,format=gray",
                   "-an", "-sn", "-f", "rawvideo", "-"], timeout)
        if len(raw) != PIXELS:
            report["warnings"].append({"type": "sample_unavailable", "seconds": round(t, 3)})
        else:
            frames.append(raw)
            observed.append(t)
    check("sampling", len(frames) == len(times), received=len(frames), requested=len(times))
    black, frozen, differences = analyze(frames)
    if black:
        report["warnings"].append({"type": "near_black_samples", "seconds": [round(observed[i], 3) for i in black]})
    if frozen:
        report["warnings"].append({"type": "similar_adjacent_samples", "seconds": [round(observed[i], 3) for i in frozen]})
    report["sampling"] = {"times": [round(t, 3) for t in observed],
                          "adjacent_mean_absolute_luma_difference": differences,
                          "resolution": [WIDTH, HEIGHT]}
    if full_decode:
        try:
            run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-threads", "1",
                 "-i", str(path), "-map", f"0:{video['index']}", "-an", "-sn", "-f", "null", "-"], timeout)
            check("complete_video_decode", True)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            check("complete_video_decode", False, reason="decode error or timeout")
    report["status"] = "PASS" if all(x["pass"] for x in report["checks"]) else "FAIL"
    return report

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("video", type=Path)
    p.add_argument("--duration", type=float)
    p.add_argument("--tolerance", type=float, default=0.1)
    p.add_argument("--size", type=int, nargs=2, metavar=("WIDTH", "HEIGHT"))
    p.add_argument("--codec")
    p.add_argument("--pixel-format")
    p.add_argument("--sha256")
    p.add_argument("--audio", choices=["any", "required", "none"], default="any")
    p.add_argument("--samples", type=int, default=24)
    p.add_argument("--full-decode", action="store_true")
    p.add_argument("--timeout", type=int, default=60, help="seconds per subprocess")
    a = p.parse_args(argv)
    try:
        r = inspect(a.video, duration=a.duration, tolerance=a.tolerance, size=a.size,
                    codec=a.codec, pixel_format=a.pixel_format, expected_hash=a.sha256,
                    audio=a.audio, samples=a.samples, full_decode=a.full_decode, timeout=a.timeout)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyError) as e:
        # Do not echo command lines, input paths or FFmpeg stderr into public CI logs.
        r = {"schema": 1, "status": "ERROR", "error_type": type(e).__name__}
    print(json.dumps(r, indent=2, allow_nan=False))
    return {"PASS": 0, "FAIL": 1, "ERROR": 2}[r["status"]]

if __name__ == "__main__":
    sys.exit(main())
