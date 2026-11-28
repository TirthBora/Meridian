# Meridian Token Optimization & Cost Modeling

This document defines token estimation heuristics, reference model pricing, and prompt compression strategies for Meridian's multi-agent orchestration.

---

## 1. Token Estimation Heuristic

Because Meridian adapters invoke external CLIs (`claude`, `gemini`, `agy`) that may not always emit exact tokenizer counts in `text` mode, `scripts/benchmark_tokens.py` provides a deterministic, dependency-free estimator:

$$\text{tokens}(s) = \text{round}\left(\frac{\lceil |s| / 4 \rceil + \lceil 1.25 \cdot N_{\text{lexemes}}(s) \rceil}{2}\right)$$

- Returns `0` for empty or whitespace-only inputs.
- Balances character density (code/JSON heavy) and word/punctuation density (prose heavy).

---

## 2. Reference Model Pricing (USD per 1M Tokens)

| Model Key | Input ($ / 1M) | Output ($ / 1M) | Typical Meridian Role |
|---|---|---|---|
| `claude-3-7-sonnet` | `$3.00` | `$15.00` | Backend & complex refactoring |
| `claude-3-5-haiku` | `$0.80` | `$4.00` | Fast classification & routing |
| `gemini-2.5-pro` | `$1.25` | `$10.00` | Security review & long-context analysis |
| `gemini-2.5-flash` | `$0.15` | `$0.60` | High-volume log/diff summarization |
| `gpt-4o` | `$2.50` | `$10.00` | Cross-model consensus fallback |
