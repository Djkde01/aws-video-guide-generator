"""AC-progress-percent: the status reports the step, a message and a percentage by measured weight.

Each recorded state is the set of keys a real run has written by then, with its fragments.
"""

import json

from test_api import (  # noqa: F401  (fixtures pytest finds by name)
    DOCUMENT_ID,
    WORKFLOW_ARN,
    call,
    deployment,
    payload,
    s3,
    states,
)

from video_guide import progress

DOC = DOCUMENT_ID
V1, V2 = f"{DOC}-1", f"{DOC}-2"
PLAN_SCORE = {"met": 3, "total": 4}
SCRIPT_SCORE = {"met": 2, "total": 4}


def plan_fragment(total):
    videos = [
        {"video_id": f"{DOC}-{n}", "title": f"Video {n}", "position": n, "total": total}
        for n in range(1, total + 1)
    ]
    return {"data": {"videos": videos, "evaluator": {"passed": False, "score": PLAN_SCORE}}}


def recorded(videos=1, chunks=4):
    """Fragments as the stages write them; a state only lists the keys written so far."""
    fragments = {
        f"documents/{DOC}/meta/ingest.json": {"data": {"characters": 10}},
        f"documents/{DOC}/meta/plan.json": plan_fragment(videos),
    }
    for n in range(1, videos + 1):
        root = f"videos/{DOC}-{n}/meta/"
        fragments[f"{root}script.json"] = {
            "data": {"transcript": "texto", "evaluator": {"passed": True, "score": SCRIPT_SCORE}}
        }
        fragments[f"{root}assemble.json"] = {"data": {"frames": 900, "chunks": chunks}}
    return fragments


def video_keys(video_id, upto, chunks_done=0):
    """The keys of one video once the steps up to `upto` have finished."""
    root = f"videos/{video_id}/"
    order = ["script", "narrate", "layout", "assemble", "render", "concat"]
    keys = {f"{root}meta/{step}.json" for step in order[: order.index(upto) + 1]}
    keys.discard(f"{root}meta/render.json")
    keys |= {f"{root}chunks/{n}.ts" for n in range(chunks_done)}
    return keys


SHARED = {f"documents/{DOC}/meta/ingest.json", f"documents/{DOC}/meta/plan.json"}


def report(keys, status="RUNNING", error=None, videos=1):
    fragments = recorded(videos)
    return progress.report(DOC, set(keys), lambda key: fragments[key], status, error)


# One video of 4 chunks, as a run writes it. The weights are the seconds of the run of 2026-11-29:
# ingest 10 (with Sanitize's 4), plan 5, script 18, narrate 37, assemble 3, render 215, concat 37,
# 325 in all.
ONE_VIDEO_RUN = [
    (set(), 0, "ingest", "Reading the document"),
    ({f"documents/{DOC}/meta/ingest.json"}, 3, "plan", "Planning the series"),
    (SHARED, 4, "script", "Writing the script"),
    (SHARED | video_keys(V1, "script"), 10, "narrate", "Recording the narration"),
    # Narrate is done but the Map layout beside it is not, so the branch is still running.
    (SHARED | video_keys(V1, "narrate"), 10, "narrate", "Recording the narration"),
    (SHARED | video_keys(V1, "layout"), 21, "assemble", "Assembling the scenes"),
    (SHARED | video_keys(V1, "assemble"), 22, "render", "Rendering the video, 0 of 4 chunks done"),
    (
        SHARED | video_keys(V1, "assemble", chunks_done=2),
        55,
        "render",
        "Rendering the video, 2 of 4 chunks done",
    ),
    (SHARED | video_keys(V1, "render", chunks_done=4), 88, "concat", "Joining the video"),
    (SHARED | video_keys(V1, "concat", chunks_done=4), 100, None, "The video is ready"),
]


def test_each_recorded_state_reports_its_step_message_and_weighted_percent():
    for keys, percent, step, message in ONE_VIDEO_RUN:
        status = "SUCCEEDED" if step is None else "RUNNING"
        answer = report(keys, status)
        assert (answer["percent"], answer["step"], answer["message"]) == (percent, step, message)


def test_the_percent_never_decreases_through_a_run():
    percents = [report(keys)["percent"] for keys, *_ in ONE_VIDEO_RUN]
    assert percents == sorted(percents)


def test_render_advances_by_finished_chunk_and_lists_them():
    answer = report(SHARED | video_keys(V1, "assemble", chunks_done=3))
    render = next(s for s in answer["videos"][0]["steps"] if s["step"] == "render")
    assert render == {
        "step": "render",
        "label": "Rendering the video",
        "state": "running",
        "message": "Rendering the video, 3 of 4 chunks done",
        "chunks": {"done": 3, "total": 4},
    }


def test_several_videos_take_the_mean_after_the_shared_steps():
    keys = SHARED | video_keys(V1, "assemble", chunks_done=2) | video_keys(V2, "script")
    answer = report(keys, videos=2)
    # 15 shared + the mean of 165.5 and 18, over 325.
    assert answer["percent"] == 32
    assert answer["step"] == "narrate"
    assert answer["message"] == "Recording the narration, video 2 of 2"
    assert [(v["video_id"], v["step"], v["percent"]) for v in answer["videos"]] == [
        (V1, "render", 53),
        (V2, "narrate", 5),
    ]


def test_only_the_last_concat_fragment_makes_one_hundred():
    keys = SHARED | video_keys(V1, "concat", 4) | video_keys(V2, "render", 4)
    assert report(keys, videos=2)["percent"] == 94
    assert report(keys | video_keys(V2, "concat", 4), "SUCCEEDED", videos=2)["percent"] == 100


def test_a_later_fragment_counts_every_earlier_step_as_done():
    # Chunks cleaned up after the join must not take the percent back.
    keys = SHARED | video_keys(V1, "concat")
    assert report(keys, "SUCCEEDED")["percent"] == 100


def test_a_replay_of_a_video_is_not_part_of_its_generation():
    replay = video_keys(f"{V1}-replay-abc", "concat", 4)
    assert report(SHARED | replay)["percent"] == 4


def test_a_failure_names_its_step_and_error_and_has_no_percent():
    answer = report(SHARED, "FAILED", "SpendLimitExceeded")
    assert answer["percent"] is None
    assert answer["step"] == "script"
    assert answer["message"] == "Writing the script failed (SpendLimitExceeded)"
    by_step = {s["step"]: s["state"] for s in answer["steps"]}
    assert by_step == {
        "ingest": "done",
        "plan": "done",
        "script": "failed",
        "narrate": "pending",
        "assemble": "pending",
        "render": "pending",
        "concat": "pending",
    }


def test_a_failure_with_several_videos_names_no_step_and_says_stopped():
    # Videos run two at a time: video 2 failed in Narrate while video 1 still wrote its script,
    # and the fragments cannot tell which one failed.
    answer = report(SHARED | video_keys(V2, "script"), "FAILED", "Lambda.Unknown", videos=2)

    assert answer["percent"] is None
    assert answer["message"] == "The generation stopped (Lambda.Unknown)"
    assert (answer["step"], states_of(answer["steps"])["script"]) == ("script", "stopped")
    first, second = answer["videos"]
    assert (first["step"], states_of(first["steps"])["script"]) == ("script", "stopped")
    assert (second["step"], states_of(second["steps"])["narrate"]) == ("narrate", "stopped")
    for steps in (answer["steps"], first["steps"], second["steps"]):
        assert "failed" not in states_of(steps).values()
    assert (first["percent"], second["percent"]) == (None, None)


def states_of(steps):
    return {s["step"]: s["state"] for s in steps}


def test_each_stage_shows_its_evaluator_score_and_never_its_remarks():
    answer = report(SHARED | video_keys(V1, "script"))
    plan = next(s for s in answer["steps"] if s["step"] == "plan")
    script = next(s for s in answer["videos"][0]["steps"] if s["step"] == "script")
    assert plan["evaluator"] == {"passed": False, "score": PLAN_SCORE}
    assert script["evaluator"] == {"passed": True, "score": SCRIPT_SCORE}


def test_the_status_route_adds_progress_and_keeps_its_fields(s3, states):  # noqa: F811
    states.start_execution(WORKFLOW_ARN, DOC, "{}")
    for key, fragment in recorded().items():
        s3.objects[key] = json.dumps(fragment).encode()
    # Written up to the script: Narrate and the Map layout are running.
    del s3.objects[f"videos/{V1}/meta/assemble.json"]

    result = payload(call("GET", f"/generations/{DOC}"))

    assert {"status", "step", "videos", "videos_total"} <= result.keys()
    assert result["started_at"] == states.executions[DOC]["startDate"].isoformat()
    assert (result["progress"]["percent"], result["progress"]["step"]) == (10, "narrate")


def test_the_status_route_hides_progress_it_cannot_read(s3, states):  # noqa: F811
    states.start_execution(WORKFLOW_ARN, DOC, "{}")
    s3.objects[f"documents/{DOC}/meta/plan.json"] = b"{}"

    result = payload(call("GET", f"/generations/{DOC}"))

    assert result["progress"] is None
    assert result["status"] == "RUNNING"


def test_evidence_the_evaluator_wrote_never_reaches_the_report():
    generation = "a" * 32
    review = {
        "passed": False,
        "score": {"met": 1, "total": 4},
        "criteria": [{"id": "topic_in_document", "video": 1, "evidence": "MODEL-TEXT", "met": 0}],
    }
    video = {"video_id": f"{generation}-1", "title": "T", "position": 1}
    fragments = {
        f"documents/{generation}/meta/plan.json": {
            "data": {"videos": [video], "evaluator": review}
        },
        f"videos/{generation}-1/meta/script.json": {"data": {"evaluator": review}},
    }

    for status in ("RUNNING", "FAILED"):
        said = progress.report(generation, set(fragments), fragments.__getitem__, status, "X")
        assert "MODEL-TEXT" not in json.dumps(said)
