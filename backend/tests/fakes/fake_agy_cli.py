"""Stand-in for `agy` emitting the recorded stream-json shapes (event/step_update/result)."""

import json
import sys
import time

args = sys.argv[1:]
if args == ["--version"]:
    print("1.5.19")
    sys.exit(0)
# Like the real agy, -p takes the NEXT argument as the prompt.
if "-p" not in args or args.index("-p") + 1 >= len(args):
    print("Error: -p requires a prompt", file=sys.stderr)
    sys.exit(2)
prompt = args[args.index("-p") + 1]
if prompt.startswith("--"):
    print(f'Error: -p took "{prompt}" as its prompt', file=sys.stderr)
    sys.exit(2)


def emit(obj):
    print(json.dumps(obj), flush=True)


emit({"event": "init", "conversation_id": "fake-conv", "init": {"cwd": ".", "tools": []}})
emit({"event": "step_update", "step_update": {"conversation_id": "fake-conv", "step_index": 0, "state": "DONE", "step_type": "user_input"}})
if "[[SLEEP]]" in prompt:
    time.sleep(120)
text = "frontend done"
chunks = (text[:8], text[8:])
if "[[SPLITLEAK]]" in prompt:
    # A GitHub token and an unknown-format bearer value, each split across deltas.
    chunks = ("config: ", "ghp_ABCDEFGHIJ", "KLMNOPQRSTUV", "WXYZ0123456789abcd", " and auth: Bear",
              "er ", "opaque", "Value", "9876543210", " done")
    text = "".join(chunks)
for chunk in chunks:
    emit({"event": "step_update", "step_update": {"conversation_id": "fake-conv", "step_index": 1, "state": "ACTIVE",
                                                  "step_type": "agent_response", "text_delta": chunk}})
emit({"event": "result", "result": {"conversation_id": "fake-conv", "status": "SUCCESS", "response": text,
                                    "duration_seconds": 0.1, "num_turns": 1,
                                    "usage": {"input_tokens": 50, "output_tokens": 10, "thinking_tokens": 3,
                                              "cache_read_tokens": 0, "total_tokens": 63}}})
