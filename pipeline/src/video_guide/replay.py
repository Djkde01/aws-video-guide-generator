"""Run one step of a previous run again, from that run's inputs, without touching the run.

The replay runs the step under a new video id, so every object it writes and every cost it records
lands under that id, apart from the run. What the step reads comes from the state it is given.
"""

import copy
import json
from typing import Any

from video_guide.handlers import steps

# The document-level steps feed every video of a run, so they are not replayed on their own.
REPLAYABLE = {
    "script": steps.script,
    "narrate": steps.narrate,
    "illustrate": steps.illustrate,
    "maps": steps.maps,
    "render": steps.render,
}


class ReplayRefused(Exception):
    """The step cannot be replayed from what was given."""


def step_input(events: list[dict], step: str, video_id: str) -> dict:
    """The input state of a step for one video, from a Step Functions execution history."""
    name = step.capitalize()
    found = None
    for event in events:
        details = event.get("stateEnteredEventDetails")
        if event.get("type") == "TaskStateEntered" and details and details["name"] == name:
            state = json.loads(details["input"])
            if state.get("video", {}).get("video_id") == video_id:
                found = state
    if found is None:
        raise ReplayRefused(f"The run never reached {name} for {video_id}")
    return found


def replay_step(step: str, state: dict, replay_id: str) -> dict:
    """Run the step on a copy of its input state, as a new video, and return its output state."""
    handler = REPLAYABLE.get(step)
    if handler is None:
        raise ReplayRefused(f"{step} cannot be replayed; replay one of: {', '.join(REPLAYABLE)}")
    replayed: dict[str, Any] = copy.deepcopy(state)
    video_id = replayed["video"]["video_id"]
    # The render reads the audio of the run it replays, unless a replayed narration gave its own.
    replayed.setdefault("audio_prefix", steps.audio_prefix(video_id))
    replayed["video"]["video_id"] = f"{video_id}-replay-{replay_id}"
    return handler(replayed, None)
