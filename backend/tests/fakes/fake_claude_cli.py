"""Stand-in for the Claude Code binary in tests.

Emits the stream-json event shapes recorded from real `claude`/`cpro` runs
(docs/CLI_VERIFICATION.md). Behaviour is selected by markers in the prompt:
[[SLEEP]] spawn a grandchild and sleep (cancel/timeout tests), [[FAIL]] report
an error result, [[LEAK]] print secret-looking text, [[ENV]] print the
environment it received, [[ARGV]] print the flags it received, [[TESTS]] reply
with a '## Test results' section, [[REJECT]] makes a reviewer request changes,
[[WRITE:path|PASS|FAIL|CODE]] writes a file into the working directory. A review prompt yields an explicit APPROVED verdict.
"""

import json
import os
import subprocess
import sys
import time

args = sys.argv[1:]
prompt = args[-1] if args else ""
model = args[args.index("--model") + 1] if "--model" in args else "fake-model"


def emit(obj):
    print(json.dumps(obj), flush=True)


emit({"type": "system", "subtype": "init", "session_id": "fake-session", "model": model})

if "[[SLEEP]]" in prompt:
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    emit({"type": "assistant", "message": {"model": model, "content": [{"type": "text", "text": f"GRANDCHILD {child.pid}"}]}})
    time.sleep(120)

if "[[PEM]]" in prompt:
    # A multi-line private key on stderr and malformed (non-JSON) stdout lines.
    for line in ("warning: dumping key", "-----BEGIN RSA PRIVATE KEY-----", "MIIEowIBAAKCAQEAsecretline1",
                 "c2VjcmV0bGluZTJzZWNyZXRsaW5lMg==", "-----END RSA PRIVATE KEY-----", "after key"):
        print(line, file=sys.stderr, flush=True)
    print("{not json at all ghp_" + "Q" * 36, flush=True)
    print("plain text sk-ant-api03-" + "Z" * 30, flush=True)

import re  # noqa: E402

for m in re.finditer(r"\[\[WRITE:([\w./-]+)\|([A-Z]+)\]\]", prompt):
    target = os.path.join(os.getcwd(), *m.group(1).split("/"))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    body = {"PASS": "def test_ok():\n    assert True\n", "FAIL": "def test_bad():\n    assert False\n"}
    with open(target, "w", encoding="utf-8") as fh:
        fh.write(body.get(m.group(2), "VALUE = 1\n"))

if "[[ENV]]" in prompt:
    text = json.dumps({"keys": sorted(os.environ), "CLAUDE_CONFIG_DIR": os.environ.get("CLAUDE_CONFIG_DIR"),
                       "ANTHROPIC_BASE_URL": os.environ.get("ANTHROPIC_BASE_URL")})
elif "[[ARGV]]" in prompt:
    text = json.dumps(args[:-1])  # every flag Meridian passed (the prompt excluded)
elif "[[LEAK]]" in prompt:
    text = "token ghp_" + "A" * 36 + " key " + os.environ.get("ANTHROPIC_API_KEY", "none")
elif "verdict word" in prompt and "[[REJECT]]" in prompt:
    text = "CHANGES_REQUESTED\n- [HIGH] missing input validation at app.py:7\n  Impact: crash on bad input\n- [LOW] naming"
elif "verdict word" in prompt:
    text = "APPROVED\n- [info] looks fine at app.py:3\n- [warning] consider a test for the empty case"
elif "[[TESTS]]" in prompt:
    text = "ACCEPTED: finding 1\n## Test results\npytest -q: 3 passed\n"
else:
    text = "done: " + prompt.splitlines()[-1][:60]

emit({"type": "assistant", "message": {"model": model, "content": [{"type": "thinking", "thinking": "..."}, {"type": "text", "text": text}]}})
failed = "[[FAIL]]" in prompt
emit({
    "type": "result", "subtype": "error_during_execution" if failed else "success", "is_error": failed,
    "result": "simulated failure" if failed else text, "session_id": "fake-session",
    "total_cost_usd": 0.0123,
    "usage": {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 5, "cache_creation_input_tokens": 7},
})
sys.exit(1 if failed else 0)
