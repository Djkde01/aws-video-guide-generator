"""Measure one structured script call on Bedrock: cold and cached latency, and cost.

Run it from the repository through its gate. The document is docs/scope.md, which this project owns.
"""

import json
import time

from aws_session import OUTPUT, ROOT, open_session, tracked_spend
from botocore.config import Config

from video_guide.quotes import quote_in_document
from video_guide.script import cycles_for, write_script
from video_guide.series import PlannedVideo

VIDEO = PlannedVideo(
    title="Qué construye este MVP",
    summary="El alcance del producto y por qué existe.",
    minutes=5,
)
# Schema compilation can take about 90 seconds, on top of writing the whole script.
CLIENT_CONFIG = Config(read_timeout=300, retries={"total_max_attempts": 1})


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    document = (ROOT / "docs" / "scope.md").read_text()
    client = open_session().client("bedrock-runtime", config=CLIENT_CONFIG)
    with tracked_spend() as ledger:
        calls = []
        for name in ("first", "second"):
            video_id = f"spike-script-{name}"
            started = time.monotonic()
            script = write_script(client, ledger, video_id, document, VIDEO, position=1, total=1)
            calls.append(
                {
                    "call": name,
                    "seconds": round(time.monotonic() - started, 1),
                    "usd": str(ledger.video_total(video_id)),
                    "cycles": len(script["cycles"]),
                    "narrated_words": sum(
                        len(cycle[beat]["narration"].split())
                        for cycle in script["cycles"]
                        for beat in cycle
                    ),
                    "quotes_found": sum(
                        quote_in_document(cycle["concept"]["quote"], document)
                        for cycle in script["cycles"]
                    ),
                }
            )
            (OUTPUT / f"script-{name}.json").write_text(
                json.dumps(script, ensure_ascii=False, indent=2)
            )

    assert all(call["cycles"] == cycles_for(VIDEO.minutes) for call in calls)
    result = {"model_response_validated": True, "calls": calls}
    (OUTPUT / "script-result.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
