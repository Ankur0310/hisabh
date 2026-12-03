"""Fuzzy string matching: rapidfuzz where it is installed (the laptop), Python's difflib where it isn't (the phone
app, where rapidfuzz has no build). Same calls and the same 0-100 scores, so callers don't care which."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

try:
    from rapidfuzz import fuzz, process
except ImportError:  # pragma: no cover - exercised on the phone build
    from difflib import SequenceMatcher

    class fuzz:  # type: ignore[no-redef]  # noqa: N801 - the same name as rapidfuzz's module
        @staticmethod
        def ratio(a: str, b: str, score_cutoff: float = 0, **_: Any) -> float:
            score = 100.0 * SequenceMatcher(None, a, b).ratio()
            return score if score >= score_cutoff else 0.0

    class process:  # type: ignore[no-redef]  # noqa: N801
        @staticmethod
        def extractOne(  # noqa: N802 - rapidfuzz's name
            query: str,
            choices: Iterable[str],
            scorer: Callable[..., float] = fuzz.ratio,
            processor: Callable[[str], str] | None = None,
            score_cutoff: float = 0,
            **_: Any,
        ) -> tuple[str, float, int] | None:
            q = processor(query) if processor else query
            best: tuple[str, float, int] | None = None
            for i, c in enumerate(choices):
                sc = scorer(q, processor(c) if processor else c)
                if sc >= score_cutoff and (best is None or sc > best[1]):
                    best = (c, sc, i)
            return best


__all__ = ["fuzz", "process"]
