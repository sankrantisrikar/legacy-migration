"""Record the guided demo from a real local run. Takes about 85 seconds, on purpose.

  python -m scripts.record_demo

Produces, all from the same run:
  docs/media/panel.png         screenshot of the caught mismatch
  docs/media/demo.mp4, .gif    the walkthrough video
  docs/demo/                   static replay of the recorded server answers (no server needed)

Refuses to run with uncommitted code, so the commit written into the replay is the code that ran.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import imageio_ffmpeg
from playwright.sync_api import sync_playwright

from scripts.live_console import ROOT, running_console

MEDIA, REPLAY, STATIC = ROOT / "docs" / "media", ROOT / "docs" / "demo", ROOT / "lma" / "static"
SIZE = {"width": 1366, "height": 768}
READ_SECONDS = [6, 6, 8, 7, 6, 13, 8, 7, 7]   # time to read each step; the last one is the end screen


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def saved(response) -> dict:
    """One server answer, as the replay page will read it."""
    request, text = response.request, response.text()
    call = {"path": response.url.split("/", 3)[3], "body": request.post_data_json}
    if call["path"] == "api/replay":
        return {**call, "lines": [json.loads(line) for line in text.splitlines()]}
    return {**call, "answer": json.loads(text)}


def build_replay(start: dict, calls: list[dict], commit: str) -> None:
    if REPLAY.exists():
        shutil.rmtree(REPLAY)
    shutil.copytree(STATIC, REPLAY)
    page = REPLAY / "index.html"
    live, replay = 'name="console-mode" content="live"', 'name="console-mode" content="replay"'
    html = page.read_text()
    assert live in html
    page.write_text(html.replace(live, replay))
    data = {"recorded_at": datetime.now(UTC).isoformat(timespec="seconds"), "commit": commit,
            "start": start, "calls": calls}
    (REPLAY / "replay.json").write_text(json.dumps(data, separators=(",", ":")) + "\n")
    (ROOT / "docs" / ".nojekyll").touch()


def encode(video: Path) -> None:
    ffmpeg = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(video)]
    subprocess.run([*ffmpeg, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "24", "-movflags", "+faststart",
                    str(MEDIA / "demo.mp4")], check=True)
    subprocess.run([*ffmpeg, "-vf", "fps=1,scale=900:-1:flags=lanczos,split[a][b];"
                    "[a]palettegen=max_colors=128:stats_mode=diff[p];[b][p]paletteuse=dither=none:diff_mode=rectangle",
                    str(MEDIA / "demo.gif")], check=True)


def main() -> None:
    if git("status", "--porcelain", "--", "lma", "legacy", "data", "specs", "results", "scripts"):
        raise SystemExit("Commit your code first, so the recording can name the commit it shows.")
    commit = git("rev-parse", "--short", "HEAD")
    MEDIA.mkdir(parents=True, exist_ok=True)
    responses = []
    with tempfile.TemporaryDirectory() as folder, running_console() as link, sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport=SIZE, record_video_dir=folder, record_video_size=SIZE)
        page = context.new_page()
        page.on("requestfinished", lambda r: responses.append(r.response()) if "/api/" in r.url else None)
        page.goto(link)
        button = page.locator("#guide-next")
        steps = len(READ_SECONDS) - 1
        for step, seconds in enumerate(READ_SECONDS, start=1):
            page.get_by_text(f"Step {step} of {steps}" if step <= steps else "Demo finished").wait_for()
            page.wait_for_timeout(700)
            if step == 6:
                page.screenshot(path=MEDIA / "panel.png")
            page.wait_for_timeout(seconds * 1000)
            if step <= steps:
                button.hover()
                page.wait_for_timeout(300)
                button.click()
        calls = [saved(response) for response in responses]
        context.close()
        browser.close()
        encode(next(Path(folder).glob("*.webm")))
    start = calls.pop(0)
    assert start["path"] == "api/start" and len(calls) == 10, [c["path"] for c in calls]
    build_replay(start["answer"], calls, commit)
    print(f"Recorded at commit {commit}. Wrote {MEDIA} and {REPLAY}")


if __name__ == "__main__":
    main()
