#!/usr/bin/env python3
"""Tighten the master render by removing dead-air pauses -> missing_part1_upload.mp4.

Each cut sits in a gap between spoken lines (after the caption has cleared), so no story beat
or caption is lost. Times are GLOBAL seconds of the untrimmed render.
"""
import subprocess

SRC, OUT, DUR = "missing_part1.mp4", "missing_part1_upload.mp4", 118.0
CUTS = [
    (23.6, 25.0),    # hold after "Wait... is that... me?"
    (47.95, 49.0),   # after "13 minutes from now?"
    (58.25, 58.95),  # after "Where did he go?"
    (72.1, 72.95),   # after "Did he want me to follow him?"
    (79.75, 80.45),  # after "I couldn't move."
    (82.6, 83.3),    # before the voicemail plays
    (98.2, 99.3),    # build-up before "One minute..."
    (115.6, DUR),    # end hold on the choice screen
]

keep, t = [], 0.0
for a, b in CUTS:
    if a > t:
        keep.append((t, a))
    t = b
if t < DUR:
    keep.append((t, DUR))

parts, labels = [], ""
for i, (a, b) in enumerate(keep):
    d = b - a
    parts.append(f"[0:v]trim={a}:{b},setpts=PTS-STARTPTS[v{i}]")
    parts.append(f"[0:a]atrim={a}:{b},asetpts=PTS-STARTPTS,"
                 f"afade=t=in:d=0.02,afade=t=out:st={d - 0.03:.3f}:d=0.03[a{i}]")
    labels += f"[v{i}][a{i}]"
fc = ";".join(parts) + f";{labels}concat=n={len(keep)}:v=1:a=1[v][a]"
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", SRC, "-filter_complex", fc,
                "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "slow", "-crf", "22",
                "-maxrate", "4M", "-bufsize", "8M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart", OUT], check=True)
total = sum(b - a for a, b in keep)
print(f"wrote {OUT}: {total:.1f}s ({int(total // 60)}:{total % 60:04.1f})")
