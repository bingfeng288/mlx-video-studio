"""Video-only stage for mlx-video-gen, run in its own process.

Rationale: generate.py loads Z-Image Turbo first and releases it in-process, but
MLX/allocator caches do not fully return memory. Splitting the two stages into
separate processes lowers peak memory on 32GB unified-memory machines.

Parameters mirror generate.py's make_video() defaults.
"""

import argparse
from pathlib import Path

from mlx_video.models.wan_2.generate import generate_video

ROOT = Path(__file__).resolve().parent / "mlx-video-gen"
VIDEO_MODEL = ROOT / "models" / "Wan2.2-TI2V-5B-MLX"
TURBO_LORA = (
    ROOT / "models" / "loras" / "LoRAs" / "Wan22-Turbo"
    / "Wan22_TI2V_5B_Turbo_lora_rank_64_fp16.safetensors"
)
FIRST_IMAGE = ROOT / "outputs" / "20261107-032533.png"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--image", default=str(FIRST_IMAGE))
    p.add_argument("--prompt", default="The camera slowly pushes in.")
    p.add_argument("--seconds", type=float, default=1.7)
    p.add_argument("--frames", type=int, default=None,
                   help="Override frame count (Wan requires 4n+1)")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--width", type=int, default=704)
    p.add_argument("--height", type=int, default=1280)
    p.add_argument("--tiling", default="auto",
                   choices=["auto", "default", "aggressive", "none"])
    p.add_argument("--out", default=str(ROOT / "outputs" / "first.mp4"))
    a = p.parse_args()

    frames = a.frames if a.frames is not None else round(a.seconds * 24) // 4 * 4 + 1
    print(f"[video_only] frames={frames} size={a.width}x{a.height} seed={a.seed}", flush=True)
    generate_video(
        model_dir=str(VIDEO_MODEL),
        image=a.image,
        prompt=a.prompt,
        width=a.width,
        height=a.height,
        num_frames=frames,
        seed=a.seed,
        loras=[(str(TURBO_LORA), 1.0)],
        steps=4,
        guide_scale=1.0,
        scheduler="euler",
        shift=5.0,
        tiling=a.tiling,
        output_path=a.out,
    )
    print(f"[video_only] done -> {a.out}", flush=True)


if __name__ == "__main__":
    main()
