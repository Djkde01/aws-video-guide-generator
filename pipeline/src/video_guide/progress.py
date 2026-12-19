"""How far a generation is, from the fragments its stages already wrote. No store of its own.

Each step weighs its measured share of a run's time, so the percentage is an estimate. Inside a
step only Render shows how far it is, by finished chunk; any other running step counts as 0 until
its fragment exists.

A stopped run of one video names its earliest unfinished step as the one that failed. With several
videos the fragments cannot tell which video's step failed, since they run two at a time, so no
step is said to have failed: every unfinished step reads "stopped", and the run names no step.
"""

import math
import re
from collections.abc import Callable
from typing import Any

# Seconds per step in the run of 2026-11-29, in docs/PERFORMANCE.md ("Staged workflow, run with
# the review feedback"); a step's weight is its mean over the runs listed, out of their total.
# Sanitize (4 s) writes the ingest fragment, so the status cannot see it apart: its seconds join
# Ingest's 6. Narrate runs beside Map layout (6 s), so that branch counts its slower side, Narrate.
MEASURED_SECONDS = {
    "ingest": (10,),
    "plan": (5,),
    "script": (18,),
    "narrate": (37,),
    "assemble": (3,),
    "render": (215,),
    "concat": (37,),
}
_MEAN = {step: sum(runs) / len(runs) for step, runs in MEASURED_SECONDS.items()}
WEIGHTS = {step: seconds / sum(_MEAN.values()) for step, seconds in _MEAN.items()}

LABELS = {
    "ingest": "Reading the document",
    "plan": "Planning the series",
    "script": "Writing the script",
    "narrate": "Recording the narration",
    "assemble": "Assembling the scenes",
    "render": "Rendering the video",
    "concat": "Joining the video",
}
SHARED = ("ingest", "plan")
PER_VIDEO = ("script", "narrate", "assemble", "render", "concat")
# The fragments that mark a step done; Narrate's branch is done once both of its sides are.
DONE_WHEN = {
    "ingest": ("ingest",),
    "plan": ("plan",),
    "script": ("script",),
    "narrate": ("narrate", "layout"),
    "assemble": ("assemble",),
    "concat": ("concat",),
}
CHUNK = re.compile(r"chunks/(\d+)\.ts")


def _shares(keys: set[str], root: str, steps: tuple[str, ...], chunks: int) -> list[float]:
    """How much of each step is done, 0 to 1."""
    shares = []
    for step in steps:
        if step == "render":
            names = (
                CHUNK.fullmatch(key.removeprefix(root)) for key in keys if key.startswith(root)
            )
            done = {int(name[1]) for name in names if name} & set(range(chunks))
            shares.append(len(done) / chunks if chunks else 0.0)
        else:
            shares.append(float(all(f"{root}meta/{name}.json" in keys for name in DONE_WHEN[step])))
    # A later step's progress means every earlier one finished, whatever was cleaned up since.
    for index in range(len(shares) - 2, -1, -1):
        if shares[index + 1] > 0:
            shares[index] = 1.0
    return shares


def _percent(fraction: float) -> int:
    # Rounded first, so float noise cannot drop a whole point.
    return min(99, math.floor(round(100 * fraction, 6)))


def _evaluator(data: dict) -> dict | None:
    # Only the verdict and score: the criteria's evidence is model text and may quote the document.
    found = data.get("evaluator")
    return {"passed": found.get("passed"), "score": found.get("score")} if found else None


def _steps(names, shares, stopped: str | None, error: str | None, details: dict) -> list[dict]:
    """Each step with its state and message; the first one not done is running, or `stopped`."""
    current = next((i for i, share in enumerate(shares) if share < 1), None)
    listed = []
    for index, (step, share) in enumerate(zip(names, shares, strict=True)):
        label = LABELS[step]
        if share >= 1:
            state, message = "done", "Done"
        elif index == current and stopped:
            state, message = stopped, f"{label} {stopped} ({error or 'unknown error'})"
        elif index == current:
            state, message = "running", label
        else:
            state, message = "pending", "Waiting"
        chunks = details.get(step, {}).get("chunks")
        if step == "render" and state == "running" and chunks:
            message = f"{label}, {chunks['done']} of {chunks['total']} chunks done"
        listed.append({"step": step, "label": label, "state": state, "message": message})
        listed[-1].update(details.get(step, {}))
    return listed


def report(
    generation_id: str,
    keys: set[str],
    read: Callable[[str], Any],
    status: str,
    error: str | None = None,
) -> dict:
    """The step, message and percent of a generation, from the keys written under it so far.

    `read` gives a listed fragment; a malformed one raises, and the caller shows no progress.
    A generation that stopped has no percent, so nothing it writes after that can grow one.
    """
    stopped = status not in ("RUNNING", "SUCCEEDED")
    document = f"documents/{generation_id}/"
    plan_key = f"{document}meta/plan.json"
    planned = read(plan_key)["data"] if plan_key in keys else {"videos": []}
    shared = _shares(keys, document, SHARED, 0)
    shared_details = {"plan": {"evaluator": _evaluator(planned)}} if plan_key in keys else {}

    videos, video_shares, weighed_videos = [], [], []
    for video in planned["videos"]:
        video_id = video["video_id"]
        # The plan names keys to look up, so it may only name this generation's own videos.
        if not re.fullmatch(rf"{generation_id}-\d+", video_id):
            raise ValueError(f"The plan of {generation_id} names another video: {video_id!r}")
        root = f"videos/{video_id}/"
        details: dict[str, dict] = {}
        if f"{root}meta/script.json" in keys:
            details["script"] = {"evaluator": _evaluator(read(f"{root}meta/script.json")["data"])}
        chunks = 0
        if f"{root}meta/assemble.json" in keys:
            chunks = read(f"{root}meta/assemble.json")["data"]["chunks"]
            if isinstance(chunks, bool) or not isinstance(chunks, int) or chunks < 1:
                raise ValueError(f"{video_id} plans {chunks!r} chunks")
        shares = _shares(keys, root, PER_VIDEO, chunks)
        if chunks:
            done = round(shares[PER_VIDEO.index("render")] * chunks)
            details["render"] = {"chunks": {"done": done, "total": chunks}}
        steps = _steps(PER_VIDEO, shares, "stopped" if stopped else None, error, details)
        weighed = sum(WEIGHTS[step] * share for step, share in zip(PER_VIDEO, shares, strict=True))
        current = next((s for s in steps if s["state"] != "done"), None)
        if stopped:
            percent = None
        elif not current:
            percent = 100
        else:
            percent = _percent(weighed / sum(WEIGHTS[step] for step in PER_VIDEO))
        videos.append(
            {
                "video_id": video_id,
                "title": video["title"],
                "position": video["position"],
                "percent": percent,
                "step": current["step"] if current else None,
                "message": current["message"] if current else "Ready",
                "steps": steps,
            }
        )
        video_shares.append(shares)
        weighed_videos.append(weighed)

    # A per-video step counts as done once every video has done it.
    least = (
        [min(column) for column in zip(*video_shares, strict=True)]
        if videos
        else [0.0] * len(PER_VIDEO)
    )
    # ponytail: several videos name no failed step; the execution history could, once verified.
    run_stopped = "stopped" if len(videos) > 1 else "failed"
    steps = _steps(
        SHARED + PER_VIDEO, shared + least, run_stopped if stopped else None, error, shared_details
    )
    fraction = sum(WEIGHTS[step] * share for step, share in zip(SHARED, shared, strict=True))
    if videos:
        fraction += sum(weighed_videos) / len(videos)
    current = next((s for s in steps if s["state"] != "done"), None)
    message = current["message"] if current else "The video is ready"
    if current and current["step"] in PER_VIDEO and not stopped:
        # The first video still at that step holds the run back, so its message is the run's.
        index = PER_VIDEO.index(current["step"])
        behind = next(n for n, shares in enumerate(video_shares) if shares[index] < 1)
        message = videos[behind]["message"]
        if len(videos) > 1:
            message = f"{message}, video {videos[behind]['position']} of {len(videos)}"
    elif current and stopped and len(videos) > 1:
        message = f"The generation stopped ({error or 'unknown error'})"
    elif not current and len(videos) > 1:
        message = f"The {len(videos)} videos are ready"
    return {
        "percent": None if stopped else 100 if videos and not current else _percent(fraction),
        "step": current["step"] if current else None,
        "message": message,
        "steps": steps,
        "videos": videos,
    }
