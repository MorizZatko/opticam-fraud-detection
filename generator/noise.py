"""Noise injectors for the synthetic data generator (plan section 5.2).

Deliberate data-quality defects are always injected so the detection
engine must tolerate them (``::test_null_tolerant``). The rates are
module constants - the single source of truth for both the generator
and the tests.

Design: every injector takes an explicit ``random.Random`` instance so
results are reproducible from the CLI seed and testable in isolation.
"""

from __future__ import annotations
import random

from generator.schemas import QAProtocolRow

#: Fraction of QA protocols whose ``timestamp`` is deliberately NULL.
NULL_TIMESTAMP_RATE = 0.03

#: Fraction of QA protocols whose ``test_duration_sec`` is deliberately NULL.
NULL_DURATION_RATE = 0.02


def inject_qa_noise(
    rows: list[QAProtocolRow], rng: random.Random
) -> list[QAProtocolRow]:
    """Return copies of ``rows`` with NULL timestamps/durations injected.

    For each row, the timestamp is dropped with probability
    :data:`NULL_TIMESTAMP_RATE` and the duration with probability
    :data:`NULL_DURATION_RATE`, independently. Timestamps already NULL
    stay NULL. The number of rows never changes.
    """
    noisy: list[QAProtocolRow] = []
    for row in rows:
        updates: dict[str, object] = {}
        if row.timestamp is not None and rng.random() < NULL_TIMESTAMP_RATE:
            updates["timestamp"] = None
        if row.test_duration_sec is not None and rng.random() < NULL_DURATION_RATE:
            updates["test_duration_sec"] = None
        noisy.append(row.model_copy(update=updates) if updates else row)
    return noisy
