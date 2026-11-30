"""Limits set per deployment."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Limits:
    max_videos: int
    min_minutes: int
    max_minutes: int
