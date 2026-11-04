"""Lambda for the render spike: 60 seconds of zoom and a four-stage map reveal at 1080p.

The source image is synthetic and detailed, so it stresses the encoder without generated content.
"""

import json
import os
import resource
import subprocess
import tempfile
import time
from pathlib import Path

WIDTH, HEIGHT, FPS = 1920, 1080, 24
ZOOM_SECONDS, STAGE_SECONDS, STAGES = 60, 5, 4
NODES = ["Documento", "Guion", "Imágenes", "Mapas", "Narración", "Render", "Video"]
EDGES = [(0, 1), (1, 2), (1, 3), (1, 4), (2, 5), (3, 5), (4, 5), (5, 6)]


def run(*args: str) -> None:
    subprocess.run(args, check=True, capture_output=True)


def dot_source(stage: int) -> str:
    """Hidden nodes stay in the layout through style=invis, so revealed nodes never move."""
    visible = (stage + 1) * len(NODES) // STAGES
    lines = [
        "digraph {",
        f'graph [size="{WIDTH / 100},{HEIGHT / 100}!", ratio=fill, dpi=100, bgcolor="#fbf3e4"];',
        'node [shape=box, style="rounded,filled", fillcolor="#e9a15b", fontname="DejaVu Sans"];',
    ]
    for index, label in enumerate(NODES):
        style = "" if index < visible else ", style=invis"
        lines.append(f'n{index} [label="{label}"{style}];')
    for source, target in EDGES:
        style = "" if max(source, target) < visible else " [style=invis]"
        lines.append(f"n{source} -> n{target}{style};")
    lines.append("}")
    return "\n".join(lines)


def render(work: Path) -> tuple[Path, dict[str, float]]:
    seconds = {}
    encode = ("-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-r", str(FPS))

    started = time.monotonic()
    source = work / "source.png"
    run(
        "ffmpeg",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=2016x1152",
        "-frames:v",
        "1",
        str(source),
    )
    zoom = work / "zoom.mp4"
    frames = ZOOM_SECONDS * FPS
    zoompan = (
        # Core returns 7:4 for a 16:9 request, so crop first instead of stretching.
        f"crop=iw:iw*9/16,zoompan=z='1+0.1*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        f":d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS}"
    )
    run(
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(source),
        "-vf",
        zoompan,
        "-frames:v",
        str(frames),
        *encode,
        str(zoom),
    )
    seconds["zoom"] = round(time.monotonic() - started, 2)

    started = time.monotonic()
    parts = []
    for stage in range(STAGES):
        dot = work / f"stage-{stage}.dot"
        image = work / f"stage-{stage}.png"
        dot.write_text(dot_source(stage))
        run("dot", "-Tpng", str(dot), "-o", str(image))
        part = work / f"stage-{stage}.mp4"
        scale = f"scale={WIDTH}:{HEIGHT}"
        run(
            "ffmpeg",
            "-v",
            "error",
            "-loop",
            "1",
            "-i",
            str(image),
            "-vf",
            scale,
            "-t",
            str(STAGE_SECONDS),
            *encode,
            str(part),
        )
        parts.append(part)
    seconds["reveal"] = round(time.monotonic() - started, 2)

    started = time.monotonic()
    listing = work / "parts.txt"
    listing.write_text("".join(f"file '{part}'\n" for part in [zoom, *parts]))
    clip = work / "clip.mp4"
    run(
        "ffmpeg", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
        "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
        "-c:v", "copy", "-c:a", "aac", "-shortest", str(clip),
    )  # fmt: skip
    seconds["compose"] = round(time.monotonic() - started, 2)
    return clip, seconds


def handler(event: dict, _context: object) -> dict:
    import boto3

    with tempfile.TemporaryDirectory() as directory:
        clip, seconds = render(Path(directory))
        key = "spike/clip.mp4"
        boto3.client("s3").upload_file(str(clip), os.environ["BUCKET"], key)
        return {
            "key": key,
            "seconds": seconds,
            "size_mb": round(clip.stat().st_size / 1_048_576, 1),
            "children_max_rss_mb": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024,
        }


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        clip, seconds = render(Path(directory))
        print(
            json.dumps({"seconds": seconds, "size_mb": round(clip.stat().st_size / 1_048_576, 1)})
        )
