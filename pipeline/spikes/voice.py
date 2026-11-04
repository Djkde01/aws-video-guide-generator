"""Synthesize the same Spanish paragraph with both generative es-MX voices, for the owner to judge.

The paragraph carries an English quote, because narration reads quotes in their original language.
"""

import json

from aws_session import OUTPUT, open_session, tracked_spend

from video_guide import config

VOICES = ("Mia", "Andres")
PARAGRAPH = (
    "Marta llega el lunes a la oficina y encuentra un cambio que nadie reconoce como propio. "
    "Nadie sabe quién debe revisarlo, ni cuándo estará listo. El documento lo resuelve con una "
    'regla simple: "Each layer has a single owner." Cada capa tiene un solo responsable, y esa '
    "persona decide cuándo su trabajo está terminado. ¿Qué habría cambiado para Marta? Habría "
    "sabido exactamente a quién preguntarle, sin perder toda la mañana."
)


def main() -> None:
    polly = open_session().client("polly")
    audio_dir = OUTPUT / "voices"
    audio_dir.mkdir(parents=True, exist_ok=True)
    with tracked_spend() as ledger:
        for voice in VOICES:
            estimate = len(PARAGRAPH) * config.NARRATION_USD_PER_MILLION_CHARACTERS / 1_000_000
            response = ledger.guarded(
                estimate,
                lambda voice=voice: polly.synthesize_speech(
                    Engine="generative",
                    LanguageCode="es-MX",
                    OutputFormat="mp3",
                    Text=PARAGRAPH,
                    VoiceId=voice,
                ),
            )
            (audio_dir / f"{voice}.mp3").write_bytes(response["AudioStream"].read())
            ledger.record_characters("spike-voice", int(response["RequestCharacters"]))
        print(json.dumps({"usd": str(ledger.video_total("spike-voice"))}))


if __name__ == "__main__":
    main()
