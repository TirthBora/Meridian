"""Backup, verification, restore preview and restore of Meridian's state.

What is backed up: the SQLite database (tasks, executions, steps, logs,
reviews, usage, agent messages, approvals, project memory, shared context)
plus a manifest (checksum, schema revision, row counts, Meridian version).
What is NOT backed up, by design: the API token (``~/.meridian/auth``), CLI
profiles and credential stores (~/.claude*, LiteLLM, gcloud). Restoring never
touches them.

Usage (stop the backend before ``restore``):
    python -m meridian.ops.backup create [--dest DIR]
    python -m meridian.ops.backup list
    python -m meridian.ops.backup verify BACKUP_DIR
    python -m meridian.ops.backup preview BACKUP_DIR
    python -m meridian.ops.backup restore BACKUP_DIR --approve
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import socket
import sqlite3
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from meridian import __version__
from meridian.config import MeridianSettings, get_settings
from meridian.db import integrity

MANIFEST = "manifest.json"
DB_FILE = "meridian.db"


class RestoreRefused(RuntimeError):
    pass


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def backups_dir(settings: MeridianSettings) -> Path:
    return Path(settings.home) / "backups" / "snapshots"


def create_backup(settings: MeridianSettings, dest: Path | None = None, label: str = "manual") -> Path:
    """Consistent online copy (SQLite backup API, safe while the backend runs) + manifest."""
    src = Path(settings.resolved_db_path)
    if not src.is_file():
        raise FileNotFoundError(f"no database at {src}")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target = Path(dest or backups_dir(settings)) / f"meridian-{stamp}-{label}"
    target.mkdir(parents=True, exist_ok=False)
    out = target / DB_FILE
    source = sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True, timeout=10)
    copy = sqlite3.connect(out)
    try:
        source.backup(copy)
    finally:
        copy.close()
        source.close()
    report = integrity.check(out)
    manifest = {
        "format": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "label": label,
        "meridian_version": __version__,
        "host": socket.gethostname(),
        "database": {"file": DB_FILE, "sha256": _sha256(out), "bytes": out.stat().st_size,
                     "revision": report.revision, "counts": report.counts, "integrity": report.integrity},
        "excluded": ["API token (~/.meridian/auth)", "CLI profiles and credential stores"],
    }
    (target / MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return target


@dataclass
class Verification:
    path: str
    ok: bool
    problems: list[str] = field(default_factory=list)
    manifest: dict = field(default_factory=dict)


def verify_backup(path: Path) -> Verification:
    path = Path(path)
    problems: list[str] = []
    manifest: dict = {}
    try:
        manifest = json.loads((path / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return Verification(str(path), False, [f"manifest unreadable: {exc}"])
    name = manifest.get("database", {}).get("file", DB_FILE)
    if name != DB_FILE:  # never follow a path from the manifest (traversal / absolute paths)
        return Verification(str(path), False, [f"unexpected database file name in manifest: {name!r}"], manifest)
    db = path / DB_FILE
    if not db.is_file():
        problems.append("database file missing")
    else:
        if _sha256(db) != manifest["database"].get("sha256"):
            problems.append("checksum mismatch (backup modified or corrupt)")
        report = integrity.check(db)
        if report.integrity != "ok":
            problems.append(f"integrity check: {report.integrity}")
        if report.foreign_key_violations:
            problems.append(f"{report.foreign_key_violations} foreign-key violation(s)")
    return Verification(str(path), not problems, problems, manifest)


def list_backups(settings: MeridianSettings) -> list[dict]:
    root = backups_dir(settings)
    out = []
    for d in sorted(root.glob("meridian-*"), reverse=True) if root.is_dir() else []:
        try:
            m = json.loads((d / MANIFEST).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append({"path": str(d), "name": d.name, "created_at": m.get("created_at"), "label": m.get("label"),
                    "revision": m.get("database", {}).get("revision"), "counts": m.get("database", {}).get("counts", {})})
    return out


def restore_preview(settings: MeridianSettings, path: Path) -> dict:
    """What a restore would change: row counts now vs in the backup. Read-only."""
    verification = verify_backup(path)
    current = integrity.check(_db_path(settings))
    backup_counts = verification.manifest.get("database", {}).get("counts", {})
    tables = sorted(set(current.counts) | set(backup_counts))
    return {
        "backup": str(path),
        "verified": verification.ok,
        "problems": verification.problems,
        "backup_revision": verification.manifest.get("database", {}).get("revision"),
        "current_revision": current.revision,
        "head_revision": current.head,
        "tables": [{"table": t, "current": current.counts.get(t, 0), "backup": backup_counts.get(t, 0),
                    "delta": backup_counts.get(t, 0) - current.counts.get(t, 0)} for t in tables],
        "destructive": any(backup_counts.get(t, 0) < current.counts.get(t, 0) for t in tables),
    }


def _db_path(settings: MeridianSettings) -> Path:
    return Path(settings.resolved_db_path)


def _backend_listening(settings: MeridianSettings) -> bool:
    host = {"0.0.0.0": "127.0.0.1", "::": "::1", "": "127.0.0.1"}.get(settings.host, settings.host)
    try:
        with socket.create_connection((host, int(settings.port)), timeout=0.5):
            return True
    except OSError:
        return False


def _db_in_use(db: Path) -> bool:
    """Windows refuses to rename a file another process has open: a reliable 'still open' probe."""
    if sys.platform != "win32" or not db.is_file():
        return False
    probe = db.with_name(db.name + ".restore-probe")
    try:
        db.rename(probe)
    except OSError:
        return True
    probe.rename(db)
    return False


def restore_backup(settings: MeridianSettings, path: Path, approve: bool = False) -> dict:
    """Replaces the live database with a verified backup. Needs explicit approval and a
    stopped backend; the current database is backed up first (label ``pre-restore``)."""
    if not approve:
        raise RestoreRefused("restore replaces the current database; re-run with --approve after reviewing 'preview'")
    verification = verify_backup(path)
    if not verification.ok:
        raise RestoreRefused(f"backup failed verification: {'; '.join(verification.problems)}")
    live = _db_path(settings)
    if _backend_listening(settings) or _db_in_use(live):
        raise RestoreRefused(f"the database is in use (backend on {settings.host}:{settings.port} or another "
                             "process holds it); stop the backend before restoring")
    safety = create_backup(settings, label="pre-restore") if live.is_file() else None
    tmp = live.with_name(live.name + ".restoring")
    shutil.copy2(Path(path) / DB_FILE, tmp)  # copy first: a failure here leaves the live DB untouched
    if integrity.check(tmp).integrity != "ok":
        tmp.unlink(missing_ok=True)
        raise RestoreRefused("copied backup failed its integrity check; live database untouched")
    # The safety backup (online backup API) already holds any un-checkpointed WAL content.
    for suffix in ("-wal", "-shm"):
        side = live.with_name(live.name + suffix)
        if side.exists():
            side.unlink()
    tmp.replace(live)
    after = integrity.check(live)
    return {"restored_from": str(path), "safety_backup": str(safety) if safety else None,
            "revision": after.revision, "integrity": after.integrity, "counts": after.counts}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m meridian.ops.backup", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create"); c.add_argument("--dest", type=Path); c.add_argument("--label", default="manual")
    sub.add_parser("list")
    for name in ("verify", "preview"):
        sub.add_parser(name).add_argument("path", type=Path)
    r = sub.add_parser("restore"); r.add_argument("path", type=Path); r.add_argument("--approve", action="store_true")
    args = parser.parse_args(argv)
    settings = get_settings()
    try:
        if args.cmd == "create":
            target = create_backup(settings, args.dest, args.label)
            result = {"created": str(target), "verified": verify_backup(target).ok}
        elif args.cmd == "list":
            result = list_backups(settings)
        elif args.cmd == "verify":
            v = verify_backup(args.path)
            result = {"path": v.path, "ok": v.ok, "problems": v.problems}
        elif args.cmd == "preview":
            result = restore_preview(settings, args.path)
        else:
            result = restore_backup(settings, args.path, approve=args.approve)
    except (RestoreRefused, FileNotFoundError, FileExistsError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
