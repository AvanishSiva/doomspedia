"""Shared test setup for rag/."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import llm  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_llm_breaker():
    """A test that makes the LLM 'fail' trips the circuit breaker; don't let it leak into the next test."""
    llm.reset_breaker()
    yield
    llm.reset_breaker()
