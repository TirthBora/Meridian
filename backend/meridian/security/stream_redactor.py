"""Streaming-safe redaction (SEC-03).

``SecretRedactor`` works on whole strings. Agent output arrives in pieces:
lines of plain text, NDJSON events, and small text deltas (agy streams words
or fragments). A secret split across pieces would pass a per-piece check.

- ``LineRedactor``: per stream, redacts each plain-text line and suppresses
  every line of a multi-line PEM private-key block (bounded: at most
  ``max_block_lines`` lines are swallowed if no END marker arrives).
- ``DeltaRedactor``: coalesces text deltas and only releases text up to a
  whitespace boundary at least ``holdback`` characters behind the end, so a
  token (which never contains whitespace) is redacted as a whole. It never
  cuts directly after a label such as ``Bearer`` or ``API_KEY=``, holds back an
  unterminated PEM block, and is bounded by ``max_buffer`` (overflowing
  unbroken content is released only after redaction, and an unterminated PEM
  block that overflows is replaced entirely).

Residual limitations (documented in SECURITY.md): secrets in a format no
pattern knows are not recognised unless loaded as literals; a token longer
than ``holdback`` with no whitespace for ``max_buffer`` characters is redacted
per window; redaction is pattern-based, not semantic.
"""

from __future__ import annotations

import re

from meridian.security.redactor import REPLACEMENT, SecretRedactor

_BEGIN = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
_END = re.compile(r"-----END [A-Z ]*PRIVATE KEY-----")
# Never release text that ends with a credential label: its value would then be
# redacted without the label, defeating label-based patterns.
_LABEL_TAIL = re.compile(
    r"(?i)(?:bearer|authorization\s*:?|x-api-key\s*:?|[A-Z0-9_\-]*(?:api_key|apikey|token|secret|password|passwd)[\"']?\s*[:=]?)\s*$"
)


class LineRedactor:
    def __init__(self, redactor: SecretRedactor, max_block_lines: int = 200) -> None:
        self.redactor = redactor
        self.max_block_lines = max_block_lines
        self._in_block: dict[str, int] = {}  # stream -> lines swallowed so far

    def feed(self, stream: str, line: str) -> str | None:
        """Return the redacted line, or None if it is inside a private-key block."""
        swallowed = self._in_block.get(stream)
        if swallowed is not None:
            if _END.search(line) or swallowed + 1 >= self.max_block_lines:
                del self._in_block[stream]
                tail = _END.split(line, maxsplit=1)[-1] if _END.search(line) else ""
                return REPLACEMENT + (self.redactor.redact(tail) if tail.strip() else "")
            self._in_block[stream] = swallowed + 1
            return None
        begin = _BEGIN.search(line)
        if begin and not _END.search(line, begin.end()):
            self._in_block[stream] = 0
            return self.redactor.redact(line[: begin.start()]) + REPLACEMENT
        return self.redactor.redact(line)


class DeltaRedactor:
    def __init__(self, redactor: SecretRedactor, holdback: int = 256, max_buffer: int = 16_384) -> None:
        if max_buffer <= holdback * 2:
            raise ValueError("max_buffer must exceed twice the holdback")
        self.redactor = redactor
        self.holdback = holdback
        self.max_buffer = max_buffer
        self._buf = ""
        self._dropping_block = False  # an oversized key block was cut off; discard until END

    def _key_spans(self) -> list[tuple[int, int]]:
        """(start, end) of every key block in the buffer; end = len+1 if unterminated."""
        spans, pos = [], 0
        while (begin := _BEGIN.search(self._buf, pos)) is not None:
            end = _END.search(self._buf, begin.end())
            spans.append((begin.start(), end.end() if end else len(self._buf) + 1))
            if end is None:
                break
            pos = end.end()
        return spans

    def _split_point(self) -> int:
        limit = len(self._buf) - self.holdback
        if limit <= 0:
            return 0
        cut = limit
        while cut > 0 and not self._buf[cut - 1].isspace():
            cut -= 1
        # Never release from inside a key block (complete or open): move the cut
        # to the block's start so the block is redacted as a whole later.
        for start, end in self._key_spans():
            if start < cut < end:
                cut = start
                while cut > 0 and not self._buf[cut - 1].isspace():
                    cut -= 1
        # Do not separate a label from the value that follows it.
        while cut > 0 and _LABEL_TAIL.search(self._buf[:cut]):
            match = _LABEL_TAIL.search(self._buf[:cut])
            cut = match.start()
            while cut > 0 and not self._buf[cut - 1].isspace():
                cut -= 1
        return cut

    def push(self, text: str) -> str:
        if self._dropping_block:
            end = _END.search(text)
            if end is None:
                return ""  # fail closed: still inside an oversized key block
            self._dropping_block = False
            text = text[end.end():]
        self._buf += text
        cut = self._split_point()
        if cut == 0 and len(self._buf) > self.max_buffer:
            begin = _BEGIN.search(self._buf)
            if begin and not _END.search(self._buf, begin.end()):
                # Unterminated key block beyond the bound: drop it, and keep
                # dropping until its END marker arrives.
                out = self.redactor.redact(self._buf[: begin.start()]) + REPLACEMENT
                self._buf = ""
                self._dropping_block = True
                return out
            cut = len(self._buf) - self.holdback  # unbroken content: bounded release
        out, self._buf = self._buf[:cut], self._buf[cut:]
        return self.redactor.redact(out) if out else ""

    def flush(self) -> str:
        out, self._buf = self._buf, ""
        self._dropping_block = False
        if not out:
            return ""
        begin = _BEGIN.search(out)
        if begin and not _END.search(out, begin.end()):
            return self.redactor.redact(out[: begin.start()]) + REPLACEMENT
        return self.redactor.redact(out)

    def pending(self) -> int:
        return len(self._buf)
