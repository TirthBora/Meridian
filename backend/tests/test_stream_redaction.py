"""SEC-03: redaction across chunk boundaries, multi-line blocks, truncation and
malformed streamed output. Redaction is pattern-based; these tests pin the
behaviour, they do not prove that every possible secret is caught."""

import asyncio
import sys
from pathlib import Path

import pytest

from meridian.adapters.process import TRUNCATION_MARKER, LaunchSpec, ProcessRunner, safe_truncate
from meridian.security import EnvSanitizer, SecretRedactor
from meridian.security.stream_redactor import DeltaRedactor, LineRedactor
from tests.conftest import FakeAntigravity, FakeClaudePro, make_fake

TOKEN = "ghp_" + "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789abcd"
PEM = ["-----BEGIN OPENSSH PRIVATE KEY-----", "b3BlbnNzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQ",
       "AAAAtzc2gtZWQyNTUxOQAAACBzZWNyZXRzZWNyZXQ", "-----END OPENSSH PRIVATE KEY-----"]


def _stream(redactor: DeltaRedactor, chunks: list[str]) -> str:
    return "".join(redactor.push(c) for c in chunks) + redactor.flush()


@pytest.mark.parametrize("cut", range(1, len(TOKEN)))
def test_token_split_at_every_position_is_redacted(cut):
    text = f"value {TOKEN[:cut]}"
    out = _stream(DeltaRedactor(SecretRedactor(), holdback=64, max_buffer=1024),
                  ["prefix ", text, TOKEN[cut:], " suffix " + "x " * 100])
    assert "ghp_" not in out and TOKEN[cut:] not in out and "[REDACTED]" in out


def test_token_split_into_single_characters():
    out = _stream(DeltaRedactor(SecretRedactor()), list(f"start {TOKEN} end"))
    assert TOKEN not in out and "ghp_" not in out and out.startswith("start ") and out.endswith(" end")


def test_label_and_unknown_format_value_split_across_deltas():
    chunks = ["auth: Bear", "er ", "opaque", "Value", "9876543210", " then " + "word " * 80]
    out = _stream(DeltaRedactor(SecretRedactor(), holdback=32, max_buffer=512), chunks)
    assert "opaqueValue9876543210" not in out and "Bearer [REDACTED]" in out


def test_assignment_label_split_from_value():
    out = _stream(DeltaRedactor(SecretRedactor(), holdback=16, max_buffer=256),
                  ["export MY_API_KEY=", " ", "s3cr3tvalue123", "\n" + "ok " * 40])
    assert "s3cr3tvalue123" not in out


def test_pem_block_streamed_in_deltas_is_redacted():
    text = "here:\n" + "\n".join(PEM) + "\nafter"
    chunks = [text[i:i + 7] for i in range(0, len(text), 7)]
    out = _stream(DeltaRedactor(SecretRedactor(), holdback=32, max_buffer=1024), chunks)
    assert "b3BlbnNz" not in out and "c2VjcmV0" not in out and out.startswith("here:") and out.endswith("after")


def test_unterminated_pem_block_is_dropped_not_leaked():
    redactor = DeltaRedactor(SecretRedactor(), holdback=32, max_buffer=256)
    out = redactor.push("intro " + PEM[0] + "\n") + "".join(redactor.push(PEM[1] + "\n") for _ in range(20))
    out += redactor.flush()
    assert "b3BlbnNz" not in out and out.startswith("intro ") and "[REDACTED]" in out


def test_buffer_is_bounded_for_unbroken_output():
    redactor = DeltaRedactor(SecretRedactor(), holdback=64, max_buffer=1024)
    peak = 0
    for _ in range(500):
        redactor.push("x" * 100)
        peak = max(peak, redactor.pending())
    assert peak <= 1024 + 100
    assert len(redactor.flush()) <= 1024 + 100


def test_line_redactor_swallows_multiline_key_blocks_per_stream():
    lr = LineRedactor(SecretRedactor())
    out = [lr.feed("stderr", line) for line in ["before", *PEM, "after " + TOKEN]]
    assert out[0] == "before" and out[1] == "[REDACTED]" and out[2] is None and out[3] is None
    assert out[4] == "[REDACTED]" and out[5] == "after [REDACTED]"
    assert lr.feed("stdout", "independent stream") == "independent stream"


def test_line_redactor_bounds_an_unterminated_block():
    lr = LineRedactor(SecretRedactor(), max_block_lines=5)
    lr.feed("stdout", PEM[0])
    results = [lr.feed("stdout", f"line{i}") for i in range(10)]
    assert results[:4] == [None] * 4 and results[4] == "[REDACTED]" and results[5] == "line5"


@pytest.mark.parametrize("limit", range(10, 60))
def test_safe_truncate_never_leaves_a_partial_token(limit):
    text = "aa bb " + TOKEN + " tail"
    out = safe_truncate(text, limit)
    body = out[: -len(TRUNCATION_MARKER)] if out.endswith(TRUNCATION_MARKER) else out
    assert "ghp_" not in body or TOKEN in body
    assert len(body) <= limit


def test_runner_truncation_and_runaway_lines_do_not_split_tokens(tmp_path):
    script = tmp_path / "long.py"
    script.write_text(
        "import sys\n"
        f"print('a ' * 45 + '{TOKEN}' + ' end')\n"          # token straddles the 100-char cut
        f"sys.stdout.write('b' * 600 + ' {TOKEN} ' + 'c' * 50); print()\n"  # runaway line, no newline for 400+
        "print('next line ok')\n"
    )

    async def run():
        lines = []

        async def on_line(_s, line):
            lines.append(line)

        await ProcessRunner().run(LaunchSpec([sys.executable, str(script)], EnvSanitizer().build_env(), Path.cwd()),
                                  key="k", on_line=on_line, timeout_sec=30, max_bytes=10**6, max_line_chars=100)
        return lines

    lines = asyncio.run(run())
    assert not any("ghp_" in line and TOKEN not in line for line in lines), lines
    assert not any(TOKEN[10:] in line for line in lines)  # no mid-token tail either
    assert lines[-1] == "next line ok"


async def test_split_deltas_from_real_adapter_never_reach_callbacks(settings):
    seen: list[str] = []
    result = await make_fake(FakeAntigravity, settings).execute(
        "[[SPLITLEAK]]", execution_key="k", stream_callback=lambda e: seen.append(e.text))
    streamed = "".join(seen)
    assert result.success
    for leak in ("ghp_ABCDEFGHIJ", "KLMNOPQRSTUV", "opaqueValue", "9876543210"):
        assert leak not in streamed and leak not in result.output
    assert "[REDACTED]" in streamed


async def test_multiline_key_and_malformed_output_from_real_adapter(settings):
    seen: list[tuple[str, str]] = []
    result = await make_fake(FakeClaudePro, settings).execute(
        "[[PEM]]", execution_key="k", stream_callback=lambda e: seen.append((e.kind, e.text)))
    dump = repr(seen) + result.output + (result.error_message or "")
    for leak in ("MIIEowIBAAKCAQEAsecretline1", "c2VjcmV0bGluZTJz", "ghp_QQQQ", "sk-ant-api03-ZZZ"):
        assert leak not in dump
    stderr = [t for k, t in seen if k == "stderr"]
    assert stderr[0] == "warning: dumping key" and stderr[-1] == "after key"


async def test_split_secret_never_persisted_in_logs(client):
    from tests.conftest import wait_terminal

    created = (await client.post("/api/v1/tasks", json={"title": "t", "prompt": "[[SPLITLEAK]]",
                                                        "primary_agent": "antigravity"})).json()
    detail = await wait_terminal(client, created["execution"]["id"])
    logs = (await client.get(f"/api/v1/executions/{detail['id']}/logs")).json()["logs"]
    dump = repr(logs) + repr(detail)
    for leak in ("ghp_ABCDEFGHIJ", "KLMNOPQRSTUV", "opaqueValue9876543210"):
        assert leak not in dump
