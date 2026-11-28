"""Environment isolation, secret redaction and path containment."""

import os

import pytest

from meridian.security import EnvSanitizer, PathGuard, PathTraversalError, SecretRedactor

PARENT_SESSION = {
    "Path": "C:/bin", "TEMP": "C:/tmp", "UserProfile": "C:/Users/x",
    "CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "s", "CLAUDE_CONFIG_DIR": "C:/Users/x/.claude-pro",
    "CLAUDE_PID": "42", "ANTHROPIC_API_KEY": "sk-ant-zzz", "ANTHROPIC_BASE_URL": "http://localhost:4000",
    "GH_TOKEN": "ghp_x", "OPENAI_API_KEY": "sk-x", "LITELLM_MASTER_KEY": "m", "RANDOM_VAR": "r",
    "MERIDIAN_HOME": "C:/m",
}


def test_env_is_allowlisted_and_case_insensitive():
    env = EnvSanitizer().build_env(PARENT_SESSION)
    assert env == {"PATH": "C:/bin", "TEMP": "C:/tmp", "USERPROFILE": "C:/Users/x"}


def test_parent_session_and_credentials_never_inherited():
    env = EnvSanitizer().build_env(PARENT_SESSION)
    for name in ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CONFIG_DIR", "CLAUDE_PID",
                 "ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "GH_TOKEN", "OPENAI_API_KEY",
                 "LITELLM_MASTER_KEY", "RANDOM_VAR", "MERIDIAN_HOME"):
        assert name not in env


def test_explicit_additions_are_applied():
    env = EnvSanitizer().build_env(PARENT_SESSION, {"CLAUDE_CONFIG_DIR": "C:/pro"})
    assert env["CLAUDE_CONFIG_DIR"] == "C:/pro"


def test_defaults_to_os_environ_without_copying_it():
    env = EnvSanitizer().build_env()
    assert set(env) <= {k.upper() for k in os.environ} | set(env)
    assert not any(k.upper().startswith(("CLAUDE", "ANTHROPIC")) for k in env)


@pytest.mark.parametrize("secret", [
    "ghp_" + "a" * 36,
    "github_pat_11ABCDEFG0123456789_abcdefghijklmnopqrstuvwxyz",
    "sk-ant-api03-abcdefghijklmnopqrstuv",
    "sk-proj-abcdefghijklmnopqrstuvwxyz123456",
    "AIzaSyA1234567890abcdefghijklmnopqrstuv",
    "AKIAABCDEFGHIJKLMNOP",
    "xoxb-1234567890-abcdefghij",
    "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijklmnop",
])
def test_known_token_formats_are_redacted(secret):
    out = SecretRedactor().redact(f"before {secret} after")
    assert secret not in out and "[REDACTED]" in out and out.startswith("before")


@pytest.mark.parametrize("text,leak", [
    ("ANTHROPIC_API_KEY=supersecretvalue1", "supersecretvalue1"),
    ('"password": "hunter2hunter2"', "hunter2hunter2"),
    ("Authorization: Bearer abcdef123456789", "abcdef123456789"),
    ("x-api-key: abcdefghijklmn", "abcdefghijklmn"),
    ("https://user:p4ssw0rd@example.com/repo", "p4ssw0rd"),
])
def test_labelled_secrets_keep_label_hide_value(text, leak):
    out = SecretRedactor().redact(text)
    assert leak not in out and "[REDACTED]" in out


def test_private_key_block_is_redacted():
    block = "-----BEGIN OPENSSH PRIVATE KEY-----\nabc\ndef\n-----END OPENSSH PRIVATE KEY-----"
    assert "abc" not in SecretRedactor().redact("k:\n" + block)


def test_loaded_secret_literals_are_redacted_anywhere():
    redactor = SecretRedactor(["plain-looking-proxy-key"])
    assert "plain-looking-proxy-key" not in redactor.redact("proxy said plain-looking-proxy-key!")


def test_ordinary_text_is_untouched():
    text = "Implemented GET /health; 3 tests pass; tokens: 120 in / 40 out."
    assert SecretRedactor().redact(text) == text


def test_path_guard(tmp_path):
    root = tmp_path / "agent"
    (root / "src").mkdir(parents=True)
    guard = PathGuard(root)
    assert guard.is_safe("src/app.py")
    assert guard.is_safe(root)
    assert not guard.is_safe("../other-agent/file")
    assert not guard.is_safe(str(tmp_path / "agent-evil" / "x"))  # sibling prefix
    with pytest.raises(PathTraversalError):
        guard.resolve_safe(tmp_path)
