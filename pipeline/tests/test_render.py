import copy
import json
from itertools import pairwise

import pytest

from video_guide.catalog import PROTAGONISTS
from video_guide.narration import MAX_ZONE_WORDS, anchor_at
from video_guide.render import narrated_zones, plan_segments
from video_guide.script import narrated_segments, transcript


@pytest.fixture
def script(recorded):
    return json.loads(recorded("script_cycles"))


def of(segments, prefix):
    return [segment for segment in segments if segment.key.startswith(prefix)]


# AC-script-visuals: what each beat shows.


def test_beat_visual_each_situation_shows_its_vector_scene_and_its_props(script):
    segments = plan_segments(script)

    for number, cycle in enumerate(script["cycles"], start=1):
        shown = of(segments, f"c{number}-situation-")
        assert shown
        for segment in shown:
            assert segment.visual == f"illustration-{number}"
            # A script with no stored protagonist draws the first one.
            assert segment.scene["protagonist"] == PROTAGONISTS[0]
            assert segment.scene["props"] == cycle["situation"]["scene"]["props"]
            assert segment.card is None and segment.map is None


@pytest.mark.parametrize("number, kind", [(1, "graph"), (2, "table"), (6, "steps")])
def test_beat_visual_a_concept_naming_two_or_more_parts_shows_its_map(script, number, kind):
    concept = script["cycles"][number - 1]["concept"]

    shown = of(plan_segments(script), f"c{number}-concept-")

    assert {segment.map[0]["kind"] for segment in shown} == {kind}
    assert all(segment.map[0] == concept["map"] for segment in shown)
    assert all(segment.card is None for segment in shown)


def test_beat_visual_a_map_shows_its_concept_quote_as_its_caption(script):
    shown = of(plan_segments(script), "c1-concept-")

    assert {segment.map[1] for segment in shown} == {"Tests come first in this guide"}
    assert {segment.map[1] for segment in of(plan_segments(script), "c2-concept-")} == {""}


def test_beat_visual_a_concept_of_one_part_shows_a_card_naming_it(script):
    concept = script["cycles"][2]["concept"]

    shown = of(plan_segments(script), "c3-concept-")

    assert shown and all(segment.map is None for segment in shown)
    cards = {json.dumps(segment.card[0]) for segment in shown}
    [card] = [json.loads(text) for text in cards]
    assert card["template"] == "hierarchy"
    assert (card["title"], card["text"], card["bullets"]) == (concept["name"], concept["point"], [])


def test_beat_visual_a_quoted_concept_card_shows_its_quote_on_its_last_zone(script):
    concept = script["cycles"][3]["concept"]

    shown = of(plan_segments(script), "c4-concept-")

    assert len(shown) == 2
    assert shown[0].card[0]["title"] == concept["name"]
    quote = shown[-1].card[0]
    assert (quote["template"], quote["text"]) == ("quote", concept["quote"])


def test_beat_visual_source_the_quote_card_names_the_concept_source(script):
    script["cycles"][3]["concept"]["source"] = "this guide"

    quote = of(plan_segments(script), "c4-concept-")[-1].card[0]

    assert quote["source"] == "this guide"


def test_beat_visual_source_a_script_stored_before_sources_names_its_concept(script):
    concept = script["cycles"][3]["concept"]
    del concept["source"]

    quote = of(plan_segments(script), "c4-concept-")[-1].card[0]

    assert quote["source"] == concept["name"]


# AC-hierarchy-bullets: a concept card carries an optional subtitle and up to 3 bullets, each shown
# from the zone whose narration names it.
SUPLENTE = ["conoce la parte", "tiene permiso para revisar", "evita que el trabajo se detenga"]


def bulleted(script, bullets, subtitle=""):
    """The zones of cycle 8's concept card, the Suplente, given these bullets and subtitle."""
    concept = script["cycles"][7]["concept"]
    concept["bullets"], concept["subtitle"] = bullets, subtitle
    return of(plan_segments(script), "c8-concept-")


def zone_showing(segments, part):
    """The index of the first zone whose card shows this part (0 is the name)."""
    return next(index for index, segment in enumerate(segments) if segment.card[1] >= part)


def test_bullet_a_card_without_bullets_shows_only_its_name_and_point(script):
    shown = bulleted(script, [])

    card = shown[0].card[0]
    assert (card["title"], card["subtitle"], card["bullets"]) == ("Suplente", "", [])


def test_bullet_the_subtitle_shows_under_the_name(script):
    card = bulleted(script, [], subtitle="Rol de respaldo")[0].card[0]

    assert card["subtitle"] == "Rol de respaldo"


def test_bullet_one_bullet_shows_from_the_zone_that_names_it(script):
    shown = bulleted(script, ["tiene permiso para revisar"])

    assert shown[-1].card[0]["bullets"] == ["tiene permiso para revisar"]
    assert shown[0].card[1] == 0
    assert shown[zone_showing(shown, 1)].text.startswith("tiene permiso para revisar")


def test_bullet_three_bullets_each_show_from_the_zone_that_names_them(script):
    shown = bulleted(script, list(SUPLENTE))

    assert shown[-1].card[0]["bullets"] == SUPLENTE
    for part, bullet in enumerate(SUPLENTE, start=1):
        assert bullet in shown[zone_showing(shown, part)].text
    # The narration is recorded by the same zones the card is shown over.
    read = [key for key, _ in narrated_zones(script) if key.startswith("c8-concept-")]
    assert read == [segment.key for segment in shown]


def test_bullet_a_fourth_bullet_and_empty_ones_are_dropped(script):
    shown = bulleted(script, ["conoce la parte", " ", *SUPLENTE[1:], "cuando el dueño no está"])

    assert shown[-1].card[0]["bullets"] == SUPLENTE


def test_bullet_a_bullet_the_narration_never_names_still_shows_before_the_next_one(script):
    # Never read, it takes a phrase between the name and the next bullet, so it shows in order.
    bullets = ["Un apoyo que nunca nombra", "evita que el trabajo se detenga"]

    shown = bulleted(script, bullets)

    assert shown[-1].card[0]["bullets"] == bullets
    assert zone_showing(shown, 1) < zone_showing(shown, 2)


def test_beat_visual_a_quoted_concept_read_in_one_zone_shows_only_its_card(script):
    concept = script["cycles"][3]["concept"]
    concept["narration"] = "Eso es un criterio de aceptación, una condición comprobable."

    [shown] = of(plan_segments(script), "c4-concept-")

    assert shown.card[0]["template"] == "hierarchy"


def test_beat_visual_a_concept_card_past_its_limits_still_names_the_concept(script):
    concept = script["cycles"][2]["concept"]
    concept["name"] = "La pirámide de pruebas de un equipo grande y ordenado"
    concept["point"] = " ".join(["palabra"] * 16)

    card = of(plan_segments(script), "c3-concept-")[0].card[0]

    assert card["template"] == "hierarchy"
    assert card["title"] == "La pirámide de pruebas de un equipo grande"
    assert card["text"] == ""


def test_beat_visual_each_consequence_shows_a_one_sentence_statement_card(script):
    segments = plan_segments(script)

    for number, cycle in enumerate(script["cycles"], start=1):
        shown = of(segments, f"c{number}-consequence-")
        assert shown
        for segment in shown:
            card = segment.card[0]
            assert card["template"] == "statement"
            assert card["text"] == cycle["consequence"]["statement"]


def test_beat_visual_a_consequence_statement_past_its_limit_is_cut_to_it(script):
    script["cycles"][0]["consequence"]["statement"] = " ".join(["palabra"] * 20)

    card = of(plan_segments(script), "c1-consequence-")[0].card[0]

    assert len(card["text"].split()) == 14


def test_beat_visual_the_summary_shows_a_card_listing_its_concepts(script):
    concepts = script["closing"]["concepts"]

    shown = of(plan_segments(script), "summary-")

    assert {segment.card[0]["template"] for segment in shown} == {"hierarchy"}
    assert shown[-1].card[0]["bullets"] == concepts
    # Each concept shows from the zone its name is read in, and the last zone shows them all.
    steps = [segment.card[1] for segment in shown]
    assert steps == sorted(steps) and steps[-1] == len(concepts)
    for index, concept in enumerate(concepts, start=1):
        [opening] = [s for s in shown if s.card[1] >= index][:1]
        assert anchor_at(opening.text, concept) is not None


def test_beat_visual_the_call_to_action_shows_its_own_statement_card(script):
    last = plan_segments(script)[-1]

    assert (last.key, last.text, last.visual) == ("cta", script["closing"]["cta"], "cta")
    assert last.card[0]["template"] == "statement"
    assert last.card[0]["text"] == script["closing"]["cta"]


def test_beat_visual_two_card_frames_in_a_row_never_share_a_template(script):
    shots = []
    for segment in plan_segments(script):
        shot = segment.visual.rsplit("-", 1)[0] if segment.card else segment.visual
        if not shots or shots[-1][0] != shot:
            shots.append((shot, segment.card[0]["template"] if segment.card else None))

    for (_, first), (_, then) in pairwise(shots):
        assert first is None or then is None or first != then


def test_beat_visual_the_opener_shows_on_its_own_card_before_the_first_scene(script):
    segments = plan_segments(script)

    assert (segments[0].key, segments[0].visual) == ("opener", "opener")
    assert segments[0].card[0]["text"] == script["opener"]
    assert segments[1].visual == "illustration-1"


# Zones: what is read, in which pieces, under which visual.


def test_zones_read_every_word_of_the_transcript_but_the_quotes_once_in_order(script):
    read = " ".join(text for _, text in narrated_zones(script))

    assert read == " ".join(narrated_segments(script))
    quotes = [cycle["concept"]["quote"] for cycle in script["cycles"] if cycle["concept"]["quote"]]
    assert all(quote in transcript(script) and quote not in read for quote in quotes)


def test_zones_keys_are_the_same_for_the_narration_and_the_visuals(script):
    assert [key for key, _ in narrated_zones(script)] == [s.key for s in plan_segments(script)]
    assert len({key for key, _ in narrated_zones(script)}) == len(narrated_zones(script))


def test_zones_never_hold_more_words_than_one_visual_holds(script):
    assert all(len(text.split()) <= MAX_ZONE_WORDS for _, text in narrated_zones(script))


def test_zones_skip_an_empty_opener(script):
    script["opener"] = ""

    assert plan_segments(script)[0].key == "c1-situation-zone1"


def test_reveal_map_stages_open_at_their_anchors_then_mark_the_parts_in_turn(script):
    shown = of(plan_segments(script), "c1-concept-")
    nodes = script["cycles"][0]["concept"]["map"]["nodes"]

    stages = [segment.map[2] for segment in shown]
    marked = [segment.map[3] for segment in shown]
    assert stages == sorted(stages) and stages[-1] == 3
    for node in nodes:
        [first] = [s for s in shown if s.map[2] >= node["stage"]][:1]
        assert anchor_at(first.text, node["anchor"]) is not None
    # Once every stage shows, the zones left mark the parts one at a time.
    assert marked[: stages.index(3) + 1] == [None] * (stages.index(3) + 1)
    assert marked[stages.index(3) + 1 :] == list(range(len(marked) - stages.index(3) - 1))


def test_reveal_a_stage_shared_by_two_parts_shows_once_both_are_named(script):
    nodes = script["cycles"][0]["concept"]["map"]["nodes"]
    nodes[1]["stage"] = nodes[0]["stage"] = 1
    nodes[2]["stage"] = 2

    shown = of(plan_segments(copy.deepcopy(script)), "c1-concept-")

    [first] = [s for s in shown if s.map[2] >= 1][:1]
    assert anchor_at(first.text, nodes[1]["anchor"]) is not None


def test_scene_is_drawn_in_the_fixed_framing_whatever_the_script_names(script):
    # A framing the model writes, or the repeat flag, never reaches the render props.
    for cycle in script["cycles"]:
        cycle["situation"]["scene"].update(shot="close", repeats=True)

    scenes = [segment.scene for segment in plan_segments(script) if segment.scene]

    assert scenes
    assert all(not {"shot", "repeats"} & set(scene) for scene in scenes)
