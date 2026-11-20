"""The protagonist's name is said at most once every 3 moments, so it never crowds a scene."""

import json
from decimal import Decimal

from conftest import FakeBedrockClient

from video_guide.cost import CostLedger
from video_guide.names import crowded, spare_name


def moment(narration, anchors=()):
    card = {"template": "statement", "anchors": list(anchors)} if anchors else None
    return {"narration": narration, "card": card}


def script_of(anecdote, connection=(), name="Laura"):
    return {
        "name": name,
        "cycles": [
            {"anecdote": {"moments": anecdote}, "connection": {"moments": list(connection)}}
        ],
    }


def answer(*narrations):
    return json.dumps({"narrations": list(narrations)})


def spared(client, script):
    return spare_name(client, CostLedger(limit_usd=Decimal("50")), "doc1-1", script)


def test_crowded_keeps_a_mention_every_3_moments_and_lists_the_rest():
    # The owner's run of 2026-11-19 said the name 2 or 3 times in 20 seconds, about 2 moments.
    said = [0, 1, 2, 3, 5, 6]
    moments = [moment(f"Laura hace {i}." if i in said else f"Ella sigue {i}.") for i in range(8)]

    assert crowded(moments, "Laura") == [1, 2, 5]


def test_crowded_matches_the_whole_name_only():
    moments = [moment("Laura empieza."), moment("Lauras y laureles."), moment("Habla con Laura.")]

    assert crowded(moments, "Laura") == [2]


def test_a_crowded_moment_is_rewritten_without_the_name_in_one_call():
    script = script_of(
        [moment("Laura abre el plan."), moment("Laura lee la tarea uno."), moment("Ella sigue.")],
        [moment("Laura entiende el plan."), moment("Laura cierra la tarea.")],
    )
    client = FakeBedrockClient(answer("Lee la tarea uno.", "Cierra la tarea."))

    spared(client, script)

    anecdote = [m["narration"] for m in script["cycles"][0]["anecdote"]["moments"]]
    connection = [m["narration"] for m in script["cycles"][0]["connection"]["moments"]]
    assert anecdote == ["Laura abre el plan.", "Lee la tarea uno.", "Ella sigue."]
    assert connection == ["Laura entiende el plan.", "Cierra la tarea."]
    assert len(client.requests) == 1
    sent = client.requests[0]
    assert "Laura" in sent["system"][0]["text"]
    # Each crowded moment comes with the one before it, so the rewrite keeps clear who acts.
    user = sent["messages"][0]["content"][0]["text"]
    assert "Laura lee la tarea uno." in user and "Laura abre el plan." in user


def test_a_rewrite_that_breaks_the_moment_keeps_the_original():
    kept = ["Laura lee la tarea uno.", "Laura anota la tarea dos.", "Laura revisa el plan."]
    script = script_of(
        [moment("Laura abre el plan."), moment(kept[0]), moment(kept[1], anchors=["la tarea dos"])],
        [moment("Laura vuelve al plan."), moment(kept[2])],
    )
    client = FakeBedrockClient(
        answer(
            # Still says the name.
            "Laura lee la tarea uno otra vez.",
            # Drops the card's anchor, so its bullet would reveal nowhere.
            "Anota la siguiente de su lista.",
            # Far shorter than the moment it replaces.
            "Revisa.",
        )
    )

    spared(client, script)

    cycle = script["cycles"][0]
    assert [m["narration"] for m in cycle["anecdote"]["moments"][1:]] == kept[:2]
    assert cycle["connection"]["moments"][1]["narration"] == kept[2]


def test_a_script_without_crowded_names_makes_no_call():
    client = FakeBedrockClient()
    script = script_of([moment("Laura abre el plan."), moment("Ella sigue."), moment("Lee.")])

    spared(client, script)
    spared(client, script_of([moment("Laura."), moment("Laura.")], name=""))

    assert len(client.requests) == 0


def test_an_invalid_answer_keeps_the_narration():
    script = script_of([moment("Laura abre el plan."), moment("Laura lee la tarea.")])
    client = FakeBedrockClient("not json")

    spared(client, script)

    assert script["cycles"][0]["anecdote"]["moments"][1]["narration"] == "Laura lee la tarea."
