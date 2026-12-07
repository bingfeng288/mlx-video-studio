"""One-command local text-to-video on this machine.

Two-stage orchestration with isolated processes (lower peak memory on 32GB):
  stage 1: Z-Image Turbo -> first frame PNG (generate.py --image-only)
  stage 2: Wan2.2 5B 4bit + Turbo LoRA -> MP4 (video_only.py)

Environment fixes baked in:
  - HF_HUB_OFFLINE / TRANSFORMERS_OFFLINE: use cached umt5-xxl tokenizer,
    avoids the 502 from the local proxy when transformers calls huggingface.co
  - HF_ENDPOINT: mirror fallback if the cache is ever incomplete

Usage:
  .venv/bin/python t2v.py "a prompt" --motion "camera slowly pushes in" --seed 42
  .venv/bin/python t2v.py "a prompt" --width 512 --height 896 --tiling aggressive
  .venv/bin/python t2v.py "unused" --skip-image --image outputs/xxx.png
"""

import argparse
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT / "mlx-video-gen"
OUTDIR = REPO / "outputs"
PY = REPO / ".venv" / "bin" / "python"

ENV = {
    **os.environ,
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "HF_ENDPOINT": "https://hf-mirror.com",
}


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("prompt", help="First-frame subject and setting (English recommended)")
    p.add_argument("--motion", default="The camera slowly pushes in.")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--seconds", type=float, default=1.7)
    p.add_argument("--width", type=int, default=704)
    p.add_argument("--height", type=int, default=1280)
    p.add_argument("--tiling", default="auto",
                   choices=["auto", "default", "aggressive", "none"])
    p.add_argument("--out", default=None, help="MP4 path")
    p.add_argument("--skip-image", action="store_true")
    p.add_argument("--image", default=None, help="Existing first-frame PNG (with --skip-image)")
    a = p.parse_args()

    if not OUTDIR.is_dir():
        OUTDIR.mkdir(parents=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    video = Path(a.out) if a.out else OUTDIR / f"{stamp}.mp4"

    if a.skip_image:
        image = Path(a.image) if a.image else OUTDIR / "20261107-032533.png"
        if not image.exists():
            print(f"[t2v] image not found: {image}", file=sys.stderr)
            return 2
    else:
        before = set(OUTDIR.glob("*.png"))
        cmd = [str(PY), "generate.py", a.prompt, "--image-only",
               "--seed", str(a.seed),
               "--width", str(a.width), "--height", str(a.height)]
        print(f"[t2v] stage 1/2: first frame (Z-Image Turbo 4bit, {a.width}x{a.height})", flush=True)
        rc = subprocess.run(cmd, cwd=REPO, env=ENV).returncode
        if rc != 0:
            print(f"[t2v] stage 1 failed (exit {rc})", file=sys.stderr)
            return rc
        new = set(OUTDIR.glob("*.png")) - before
        if not new:
            print("[t2v] stage 1 produced no PNG", file=sys.stderr)
            return 3
        image = max(new, key=lambda f: f.stat().st_mtime)
    print(f"[t2v] first frame: {image}", flush=True)

    cmd = [
        str(PY), str(ROOT / "video_only.py"),
        "--image", str(image),
        "--prompt", a.motion,
        "--seed", str(a.seed),
        "--seconds", str(a.seconds),
        "--width", str(a.width),
        "--height", str(a.height),
        "--tiling", a.tiling,
        "--out", str(video),
    ]
    print("[t2v] stage 2/2: video (Wan2.2 5B 4bit + Turbo LoRA)", flush=True)
    rc = subprocess.run(cmd, cwd=ROOT, env=ENV).returncode
    if rc == 0:
        print(f"[t2v] done -> {video}", flush=True)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
