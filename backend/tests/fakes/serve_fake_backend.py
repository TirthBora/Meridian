"""Serve the real Meridian app with fake-CLI adapters, for end-to-end checks.

Everything is real (auth, Origin/Host guards, scheduler, DB, migrations, SSE,
tickets, WebSockets) except the agent binaries, which are replaced by the fake
CLIs in this directory. No paid agent runs, no access to real worktrees.

    python tests/fakes/serve_fake_backend.py --home <tmp dir> --port 8765 \
        --dashboard-origin http://127.0.0.1:3100

The API token is created at <home>/auth/api_token (owner-only), exactly as in
production; point the dashboard's MERIDIAN_HOME at the same directory.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

import uvicorn  # noqa: E402

from meridian.adapters.registry import AdapterRegistry  # noqa: E402
from meridian.config import MeridianSettings  # noqa: E402
from meridian.db.seed import AGENT_DEFINITIONS, worktree_for  # noqa: E402
from meridian.main import create_app  # noqa: E402
from tests.conftest import FAKE_CLASSES, make_fake  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", required=True, type=Path)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--dashboard-origin", action="append", default=[])
    args = parser.parse_args()

    settings = MeridianSettings(
        home=args.home,
        worktree_root=args.home / "fake-worktrees",
        validate_workspaces=False,
        cors_origins=args.dashboard_origin or ["http://127.0.0.1:3100"],
        default_step_timeout_sec=60,
        cancel_grace_sec=1.0,
    )
    settings.ensure_directories()
    for defn in AGENT_DEFINITIONS:
        worktree_for(defn, settings).mkdir(parents=True, exist_ok=True)
    registry = AdapterRegistry(settings)
    for cls in FAKE_CLASSES:
        registry.register(make_fake(cls, settings))
    uvicorn.run(create_app(settings, registry), host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
