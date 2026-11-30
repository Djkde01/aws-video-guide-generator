import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts" / "check_render_time.py"
DONE = {
    "status": "SUCCEEDED",
    "render_seconds": 400.0,
    "video": {"video_key": "videos/g-1/video.mp4", "duration_seconds": 230.0},
}


def check(
    tmp_path: Path, report: dict | None, max_minutes: str = "12"
) -> subprocess.CompletedProcess:
    path = tmp_path / "run.json"
    if report is not None:
        path.write_text(json.dumps(report))
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--report", str(path), "--max-minutes", max_minutes],
        capture_output=True,
        text=True,
    )


def test_passes_a_finished_run_that_rendered_within_the_limit(tmp_path):
    assert check(tmp_path, DONE).returncode == 0


def test_fails_a_render_over_the_limit(tmp_path):
    result = check(tmp_path, DONE, max_minutes="6")
    assert result.returncode == 1
    assert "6.7 minutes" in result.stderr


def test_fails_a_run_that_did_not_succeed_or_stored_no_video(tmp_path):
    result = check(tmp_path, {**DONE, "status": "FAILED", "video": {}})
    assert result.returncode == 1
    assert "FAILED" in result.stderr
    assert "no video" in result.stderr


def test_fails_without_a_report(tmp_path):
    result = check(tmp_path, None)
    assert result.returncode == 1
    assert "No run report" in result.stderr
