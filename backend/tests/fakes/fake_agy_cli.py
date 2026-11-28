"""Stand-in for `agy` emitting the recorded stream-json shapes (event/step_update/result)."""

import json
import sys
import time

prompt = sys.argv[-1] if len(sys.argv) > 1 else ""


def emit(obj):
    print(json.dumps(obj), flush=True)


emit({"event": "init", "conversation_id": "fake-conv", "init": {"cwd": ".", "tools": []}})
emit({"event": "step_update", "step_update": {"conversation_id": "fake-conv", "step_index": 0, "state": "DONE", "step_type": "user_input"}})
if "[[SLEEP]]" in prompt:
    time.sleep(120)
text = "frontend done"
for chunk in (text[:8], text[8:]):
    emit({"event": "step_update", "step_update": {"conversation_id": "fake-conv", "step_index": 1, "state": "ACTIVE",
                                                  "step_type": "agent_response", "text_delta": chunk}})
emit({"event": "result", "result": {"conversation_id": "fake-conv", "status": "SUCCESS", "response": text,
                                    "duration_seconds": 0.1, "num_turns": 1,
                                    "usage": {"input_tokens": 50, "output_tokens": 10, "thinking_tokens": 3,
                                              "cache_read_tokens": 0, "total_tokens": 63}}})
