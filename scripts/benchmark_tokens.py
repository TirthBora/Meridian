#!/usr/bin/env python3
"""Token estimation, prompt compression, and cost benchmarking for Meridian."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import asdict, dataclass
from typing import Sequence

# Pricing per 1M tokens (USD) — reference rates for cost estimation.
MODEL_PRICING_USD_PER_1M: dict[str, dict[str, float]] = {
    "claude-3-7-sonnet": {"input": 3.00, "output": 15.00},
    "claude-3-5-haiku": {"input": 0.80, "output": 4.00},
    "gemini-2.5-pro": {"input": 1.25, "output": 10.00},
    "gemini-2.5-flash": {"input": 0.15, "output": 0.60},
    "gpt-4o": {"input": 2.50, "output": 10.00},
}

_WORD_OR_SYMBOL_RE = re.compile(r"\w+|[^\w\s]", re.UNICODE)


@dataclass(frozen=True)
class TokenEstimate:
    """Estimated token counts and cost breakdown for a prompt/completion pair."""

    model: str
    char_count: int
    word_count: int
    estimated_input_tokens: int
    estimated_output_tokens: int
    estimated_cost_usd: float


def estimate_tokens(text: str) -> int:
    """Estimate token count using a deterministic hybrid char/lexeme heuristic.

    Combines character-based (~4 chars/token) and lexeme-based (~1.3 tokens/lexeme)
    estimates, returning ``0`` for empty/whitespace-only strings.
    """
    if not text or not text.strip():
        return 0
    char_est = math.ceil(len(text) / 4.0)
    lexemes = len(_WORD_OR_SYMBOL_RE.findall(text))
    lexeme_est = math.ceil(lexemes * 1.25)
    return max(1, round((char_est + lexeme_est) / 2.0))


def estimate_cost_usd(
    model: str,
    input_tokens: int,
    output_tokens: int,
) -> float:
    """Compute estimated USD cost for ``model`` given input and output token counts."""
    if model not in MODEL_PRICING_USD_PER_1M:
        raise ValueError(f"Unknown model pricing key: {model}")
    if input_tokens < 0 or output_tokens < 0:
        raise ValueError("Token counts must be non-negative")
    rates = MODEL_PRICING_USD_PER_1M[model]
    cost = (input_tokens / 1_000_000.0) * rates["input"] + (
        output_tokens / 1_000_000.0
    ) * rates["output"]
    return round(cost, 6)


def estimate_usage(
    prompt: str,
    model: str = "claude-3-7-sonnet",
    expected_output_tokens: int = 512,
) -> TokenEstimate:
    """Estimate input tokens, output tokens, and USD cost for a prompt."""
    in_tokens = estimate_tokens(prompt)
    cost = estimate_cost_usd(model, in_tokens, expected_output_tokens)
    return TokenEstimate(
        model=model,
        char_count=len(prompt),
        word_count=len(prompt.split()),
        estimated_input_tokens=in_tokens,
        estimated_output_tokens=expected_output_tokens,
        estimated_cost_usd=cost,
    )
