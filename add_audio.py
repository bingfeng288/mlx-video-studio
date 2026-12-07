"""Add an audio track to a locally generated (silent) MP4.

The Wan2.2 / Z-Image pipeline produces video-only MP4s. This script mixes audio
in post with ffmpeg and copies the video stream (no re-encode, no quality loss).

Audio sources (at least one required):
  --text      Chinese/English narration via macOS built-in TTS (`say`)
  --bgm       Any local audio file (mp3/wav/m4a/aiff...), looped/trimmed to fit

Both are resampled to 48 kHz stereo, padded/trimmed to the exact video duration,
faded in/out, mixed with amix(normalize=0), limited to avoid clipping, then muxed
as AAC 192k. Any pre-existing audio stream in the input video is replaced.

Verified on this machine (M6 / macOS 27.2):
  - `say -v Tingting` works (2.41s for a 10-character Chinese sentence).
  - Newer "enhanced" voices (Eddy, Sandy, Flo ...) are listed but NOT downloaded;
    they silently produce a ~0.01s empty file. Use Tingting, or download the voice
    in System Settings > Accessibility > Spoken Content > System Voice.

Usage:
  python add_audio.py --video outputs/clip.mp4 --out outputs/clip_av.mp4 \
      --text "轻盈自在，随心而动。"
  python add_audio.py --video outputs/clip.mp4 --out outputs/clip_bgm.mp4 \
      --bgm ~/Music/track.mp3 --bgm-volume 0.25
  python add_audio.py --video outputs/clip.mp4 --out outputs/clip_full.mp4 \
      --text "轻盈自在，随心而动。" --bgm audio/ambient.wav
"""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def probe(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,codec_name", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    return json.loads(out)


def duration(path: Path) -> float:
    return float(probe(path)["format"]["duration"])


def run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print("  command:", " ".join(cmd), file=sys.stderr)
        print("  stderr :", r.stderr[-1500:], file=sys.stderr)
        raise SystemExit(f"ffmpeg failed (exit {r.returncode})")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--video", required=True, help="Input MP4 (video-only or with audio)")
    p.add_argument("--out", required=True, help="Output MP4 with AAC audio")
    p.add_argument("--text", default=None, help="Narration text for macOS TTS")
    p.add_argument("--voice", default="Tingting", help="say voice (default: Tingting, zh_CN)")
    p.add_argument("--rate", type=int, default=180, help="say words-per-minute (default 180)")
    p.add_argument("--bgm", default=None, help="Background audio file")
    p.add_argument("--bgm-volume", type=float, default=0.22, help="BGM gain (default 0.22)")
    p.add_argument("--voice-volume", type=float, default=1.0, help="Narration gain")
    p.add_argument("--fade", type=float, default=0.15, help="Fade in/out seconds")
    a = p.parse_args()

    video, out = Path(a.video).expanduser(), Path(a.out).expanduser()
    if not video.is_file():
        print(f"video not found: {video}", file=sys.stderr)
        return 2
    if not a.text and not a.bgm:
        print("need at least one of --text / --bgm", file=sys.stderr)
        return 2

    dur = duration(video)
    vstreams = [s for s in probe(video)["streams"] if s["codec_type"] == "video"]
    if not vstreams:
        print("input has no video stream", file=sys.stderr)
        return 2
    print(f"[audio] video {video.name}: {dur:.3f}s, {vstreams[0]['codec_name']}")

    # WorkBuddy's Python shim drops mkdir(exist_ok=True); guard explicitly.
    if not out.parent.is_dir():
        out.parent.mkdir(parents=True)

    with tempfile.TemporaryDirectory(prefix="t2v-audio-") as td:
        tmp = Path(td)
        inputs: list[str] = ["-i", str(video)]
        labels: list[str] = []
        filters: list[str] = []

        # ---- narration via macOS TTS -------------------------------------
        if a.text:
            raw = tmp / "voice.aiff"
            run(["say", "-v", a.voice, "-r", str(a.rate), "-o", str(raw), a.text])
            vdur = duration(raw)
            if vdur < 0.1:
                print(f"voice '{a.voice}' produced an empty file ({vdur:.3f}s). "
                      "It is listed but not downloaded. Use Tingting, or install "
                      "the voice in System Settings > Accessibility > Spoken Content.",
                      file=sys.stderr)
                return 3
            # Fit narration into the clip with atempo (preserves pitch).
            budget = max(0.3, dur - 0.12)
            atempo = min(2.0, max(0.5, vdur / budget)) if vdur > budget else 1.0
            print(f"[audio] narration {vdur:.3f}s -> fit {budget:.3f}s "
                  f"(atempo {atempo:.3f}), voice={a.voice}")
            inputs += ["-i", str(raw)]
            idx = len([x for x in inputs if x == "-i"]) - 1
            chain = [
                f"[{idx}:a]aresample=48000",
                f"atempo={atempo:.6f}" if atempo != 1.0 else "anull",
                "apad", f"atrim=0:{dur:.6f}", "asetpts=N/SR/TB",
                f"afade=t=in:st=0:d={a.fade:.3f}",
                f"afade=t=out:st={max(0, dur - a.fade):.3f}:d={a.fade:.3f}",
                f"volume={a.voice_volume}",
                "aformat=channel_layouts=stereo",
            ]
            filters.append(",".join(chain) + "[n]")
            labels.append("[n]")

        # ---- background audio (looped / trimmed) ------------------------
        if a.bgm:
            bgm = Path(a.bgm).expanduser()
            if not bgm.is_file():
                print(f"bgm not found: {bgm}", file=sys.stderr)
                return 2
            print(f"[audio] bgm {bgm.name}: {duration(bgm):.3f}s, gain {a.bgm_volume}")
            inputs += ["-stream_loop", "-1", "-i", str(bgm)]
            idx = len([x for x in inputs if x == "-i"]) - 1
            chain = [
                f"[{idx}:a]aresample=48000",
                f"atrim=0:{dur:.6f}", "asetpts=N/SR/TB",
                f"afade=t=in:st=0:d={min(0.3, dur / 3):.3f}",
                f"afade=t=out:st={max(0, dur - min(0.3, dur / 3)):.3f}"
                f":d={min(0.3, dur / 3):.3f}",
                f"volume={a.bgm_volume}",
                "aformat=channel_layouts=stereo",
            ]
            filters.append(",".join(chain) + "[b]")
            labels.append("[b]")

        if len(labels) == 2:
            filters.append("".join(labels) +
                           "amix=inputs=2:duration=first:normalize=0,"
                           "alimiter=limit=0.95[a]")
        else:
            filters.append(f"{labels[0]}anull[a]")

        cmd = ["ffmpeg", "-hide_banner", "-v", "error", "-y", *inputs,
               "-filter_complex", ";".join(filters),
               "-map", "0:v:0", "-map", "[a]",
               "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
               "-ar", "48000", "-ac", "2", "-t", f"{dur:.6f}",
               "-movflags", "+faststart", str(out)]
        run(cmd)

    # ---- verify ---------------------------------------------------------
    info = probe(out)
    streams = info["streams"]
    aud = [s for s in streams if s["codec_type"] == "audio"]
    odur = float(info["format"]["duration"])
    print(f"[audio] output: {out.name}, {odur:.3f}s, "
          f"{len([s for s in streams if s['codec_type'] == 'video'])} video + "
          f"{len(aud)} audio stream(s)")
    if not aud:
        print("FAIL: no audio stream in output", file=sys.stderr)
        return 4
    print(f"[audio] audio codec: {aud[0]['codec_name']}, duration delta: "
          f"{abs(odur - dur):.4f}s")
    print(f"[audio] done -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
