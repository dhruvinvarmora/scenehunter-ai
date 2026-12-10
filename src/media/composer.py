"""Compilation (16:9) and Vertical Reel (9:16) builder using FFmpeg."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Any

from src.config import settings, slugify
from src.video.metadata import probe_video_stream


def _run_ffmpeg(cmd: list[str]) -> None:
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg failed ({proc.returncode}): {proc.stderr[-600:]}")


def _has_audio_stream(video_path: str) -> bool:
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a",
            "-show_entries",
            "stream=index",
            "-of",
            "csv=p=0",
            video_path,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    return bool(proc.stdout.strip())


def build_compilation(
    appearances: list[dict[str, Any]],
    title: str,
    fmt: str = "9:16",
    aspect_mode: str = "face_crop",
    output_dir: Path | None = None,
) -> tuple[str, float]:
    """Concatenate selected appearance clips into a 16:9 compilation or 9:16 Reel."""
    if not appearances:
        raise ValueError("At least one appearance clip is required to build a compilation.")

    out_root = output_dir or settings.compilations_dir
    out_root.mkdir(parents=True, exist_ok=True)
    safe_name = slugify(title)
    out_path = out_root / f"{safe_name}_{fmt.replace(':', 'x')}.mp4"

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        normalized_clips: list[Path] = []

        for idx, item in enumerate(appearances):
            src = item["clip_path"]
            norm_clip = tmp_dir / f"seg_{idx:04d}.mp4"
            has_audio = _has_audio_stream(src)

            if fmt == "9:16":
                if aspect_mode == "face_crop":
                    bbox = item.get("bbox") or [0, 0, 100, 100]
                    face_cx = (float(bbox[0]) + float(bbox[2])) / 2.0
                    vf = (
                        f"crop=w='min(iw,ih*9/16)':h=ih:"
                        f"x='max(0,min(iw-ow,{face_cx}-ow/2))':y=0,"
                        f"scale=1080:1920,setsar=1"
                    )
                else:
                    vf = (
                        "split[orig][bg];"
                        "[bg]scale=1080:1920:force_original_aspect_ratio=increase,"
                        "crop=1080:1920,boxblur=20:5[blurred];"
                        "[orig]scale=1080:-2:force_original_aspect_ratio=decrease[fg];"
                        "[blurred][fg]overlay=(W-w)/2:(H-h)/2,setsar=1"
                    )
            else:
                vf = "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1"

            cmd = ["ffmpeg", "-y", "-i", src]
            if not has_audio:
                cmd.extend(["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100", "-shortest"])

            cmd.extend(
                [
                    "-vf",
                    vf,
                    "-r",
                    "25",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "20",
                    "-c:a",
                    "aac",
                    "-ar",
                    "44100",
                    "-ac",
                    "2",
                    str(norm_clip),
                ]
            )
            _run_ffmpeg(cmd)
            normalized_clips.append(norm_clip)

        concat_file = tmp_dir / "concat.txt"
        concat_lines = [f"file '{p.as_posix()}'" for p in normalized_clips]
        concat_file.write_text("\n".join(concat_lines), encoding="utf-8")

        _run_ffmpeg(
            [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_file),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(out_path),
            ]
        )

    _, _, duration_sec, _, _ = probe_video_stream(out_path)
    return str(out_path), float(duration_sec)
