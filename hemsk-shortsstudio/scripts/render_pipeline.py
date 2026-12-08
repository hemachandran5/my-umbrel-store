#!/usr/bin/env python3
"""Audio-first render pipeline using rust-motion (no Chromium!)."""

import json
import os
import subprocess
import sys
from pathlib import Path

DATA_DIR = Path(os.environ.get("DATA_DIR", "/app/data"))
CONCURRENCY = os.environ.get("RUST_MOTION_CONCURRENCY", "4")


def run(cmd: list[str], cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess:
    print(f"[render] $ {' '.join(cmd)}", flush=True)
    return subprocess.run(cmd, cwd=str(cwd) if cwd else None, check=check, text=True, capture_output=True)


def get_audio_duration(audio_path: Path) -> float:
    res = run([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(audio_path),
    ])
    return round(float(res.stdout.strip()), 2)


def update_status(project_dir: Path, status: str, detail: str = "", output_file: str = "") -> None:
    status_path = project_dir / "status.json"
    data = {"status": status, "detail": detail}
    if output_file:
        data["output_file"] = output_file
    status_path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def main() -> None:
    if len(sys.argv) < 3:
        print("Usage: render_pipeline.py <slug> <audio_path>", file=sys.stderr)
        sys.exit(1)

    slug = sys.argv[1]
    audio_path = Path(sys.argv[2])
    project_dir = DATA_DIR / "projects" / slug
    output_dir = DATA_DIR / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        update_status(project_dir, "measuring_audio", "Checking voiceover duration...")
        duration_sec = get_audio_duration(audio_path)
        fps = 30
        total_frames = max(30, int(round(duration_sec * fps)))
        script_data = json.loads((project_dir / "script.json").read_text(encoding="utf-8"))

        scene_rhai = project_dir / "scene.rhai"
        props_json = project_dir / "props.json"
        props_json.write_text(json.dumps({
            "title": script_data.get("title", slug),
            "beats": script_data.get("beats", []),
            "background": "#0f1117",
            "accent": "#4f8cff",
        }, indent=2), encoding="utf-8")

        update_status(project_dir, "generating_scene", f"Generating {duration_sec}s Rhai scene via OpenCode...")
        prompt = (
            f"Write a valid rust-motion Rhai script in {scene_rhai} for a 1080x1920 vertical video "
            f"({total_frames} frames at {fps} fps, {duration_sec} seconds). "
            f"Signature must be: fn render(ctx, props) {{ let output = scene(); ... output }}. "
            f"Use output.rect(), output.circle(), output.text_bold(), output.text(), output.text_box(), "
            f"and interpolate() from ctx.frame / ctx.duration / ctx.progress to animate through these timed beats:\n"
            f"{json.dumps(script_data.get('beats', []), indent=2)}\n"
            f"Use dark background #0f1117, accent #4f8cff, white #ffffff headlines, and crisp animated cards. "
            f"Write ONLY valid Rhai syntax to {scene_rhai}."
        )

        oc_res = run(["opencode", "run", prompt], cwd=project_dir, check=False)
        if oc_res.returncode != 0 or not scene_rhai.exists():
            raise RuntimeError(f"OpenCode failed: {oc_res.stderr or oc_res.stdout}")

        update_status(project_dir, "rendering_video", f"Rendering {total_frames} frames with rust-motion...")
        final_mp4 = output_dir / f"{slug}.mp4"
        run([
            "rust-motion", "render",
            "--script", str(scene_rhai),
            "--props", str(props_json),
            "--output", str(final_mp4),
            "--width", "1080",
            "--height", "1920",
            "--fps", str(fps),
            "--duration", str(total_frames),
            "--concurrency", CONCURRENCY,
            "--audio", str(audio_path),
        ], cwd=project_dir)

        update_status(project_dir, "done", f"Ready ({duration_sec}s)", output_file=f"{slug}.mp4")
        print(f"[render] Completed: {final_mp4}")

    except Exception as exc:
        print(f"[render] Error: {exc}", file=sys.stderr)
        update_status(project_dir, "error", str(exc))
        sys.exit(1)


if __name__ == "__main__":
    main()
