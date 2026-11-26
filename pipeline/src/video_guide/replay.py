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
    "maps": steps.maps,
    "render_props": steps.render_props,
}


class ReplayRefused(Exception):
    """The step cannot be replayed from what was given."""


def step_input(events: list[dict], step: str, video_id: str) -> dict:
    """The input state of a step for one video, from a Step Functions execution history."""
    # The workflow names a state by its handler's words joined: render_props is RenderProps.
    name = "".join(word.capitalize() for word in step.split("_"))
    found = None
    for event in events:
        details = event.get("stateEnteredEventDetails")
        if event.get("type") == "TaskStateEntered" and details and details["name"] == name:
            state = json.loads(details["input"])
            recorded = state.get("video_id", state.get("video", {}).get("video_id"))
            if recorded == video_id:
                found = state
    if found is None:
        raise ReplayRefused(f"The run never reached {name} for {video_id}")
    return found


def replay_step(step: str, state: dict, replay_id: str) -> dict:
    """Run the step on a copy of its input state, as a new video, and return its output state."""
    handler = REPLAYABLE.get(step)
    if handler is None:
        raise ReplayRefused(f"{step} cannot be replayed; replay one of: {', '.join(REPLAYABLE)}")
    if "video_id" not in state:
        raise ReplayRefused(
            "This run was recorded before the plan was stored in plan.json and read by video id; "
            "replay a run started after that change"
        )
    replayed: dict[str, Any] = copy.deepcopy(state)
    video_id = replayed["video_id"]
    replayed["video_id"] = f"{video_id}-replay-{replay_id}"
    replayed["replay_of"] = state.get("replay_of", video_id)
    return handler(replayed, None)
