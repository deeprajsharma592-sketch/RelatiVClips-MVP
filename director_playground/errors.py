"""Errors raised by the isolated director playground."""

from __future__ import annotations


class PlaygroundError(RuntimeError):
    """A playground operation was refused before it could touch anything."""
