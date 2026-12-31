# FrameProof

A read-only command-line quality gate for video export pipelines. It generalizes a practical QA module developed during experiments with panoramic image-to-video and long-form nature-video production. It is an early independent release, not a finished production suite.

## Why
A render can produce a playable file with the wrong dimensions, duration, codec or audio configuration. FrameProof checks that deliverables match explicit requirements, optionally verifies the entire video decode, and flags sampled black or nearly identical frames, producing JSON suitable for a CI or agent queue.

## Quick start
Requires Python 3.10+ and FFmpeg/ffprobe on PATH. No Python dependencies. Windows, Linux and macOS are intended targets; initial tests run on Linux.

```bash
python frameproof.py export.mp4 --duration 18 --size 1920 1080 --codec h264 --pixel-format yuv420p --audio none --samples 24 --full-decode --timeout 120 > report.json
```

Generate a test clip without any third-party media:

```bash
ffmpeg -f lavfi -i testsrc2=size=640x360:rate=24:duration=3 -c:v libx264 -pix_fmt yuv420p demo.mp4
python frameproof.py demo.mp4 --duration 3 --size 640 360 --codec h264 --audio none --samples 6
python -m unittest discover -s tests -v
```

Exit codes: 0 checks passed; 1 requirement failed; 2 inspection error. Warnings require review and do not automatically fail an intentionally dark or still scene. Verify SHA-256 with `--sha256 EXPECTED`. Sample screening uses evenly spaced seeks and small grayscale frames; it is not guaranteed to find every brief defect. The optional full video decode scans the primary picture stream, not the audio or soundtrack. Runtime can be substantial on long exports; set timeout explicitly. A PASS does not certify aesthetics, actual visual motion, copyright, audio quality or safety for publication. Always review the footage.

## Design
- Local-only inspection; no network calls, uploads, credentials, or output edits.
- Bounded frame samples; report omits input absolute paths and raw stderr.
- Explicit policy checks and separate warnings.
- Synthetic fixtures, no personal footage or assets.

## Roadmap
Add cross-platform automated CI validation, streaming audio analysis for clipping and silence, variable frame rate checks, and optional batch manifests. Contributions and reproducible bug reports are welcome.

MIT license.
