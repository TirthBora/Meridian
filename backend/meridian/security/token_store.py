"""The local API token: generation, owner-only storage, rotation.

Location: ``<MERIDIAN_HOME>/auth/api_token`` (default ``~/.meridian/auth/api_token``).

- 256 bits from ``secrets`` (url-safe text).
- Created exclusively; on Windows the file is stripped of inherited ACEs and
  granted to the current user's SID only (via ``icacls``) *before* the token is
  written; on POSIX the directory is 0700 and the file 0600.
- Rotation writes a new restricted file and atomically replaces the old one.
- Recovery: delete the file; a new token is generated on next startup.
- The token is never logged, printed by the server, or returned by the API.
"""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
from pathlib import Path

TOKEN_BYTES = 32
_MIN_LEN = 40


def token_path(home: Path) -> Path:
    return Path(home) / "auth" / "api_token"


def current_user_sid() -> str:
    """String SID of the user running this process (Windows only)."""
    import ctypes
    from ctypes import wintypes

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                           ctypes.POINTER(wintypes.DWORD)]
    advapi.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.LocalFree.argtypes = [ctypes.c_void_p]

    token = wintypes.HANDLE()
    if not advapi.OpenProcessToken(k32.GetCurrentProcess(), 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
        raise OSError(ctypes.get_last_error(), "OpenProcessToken failed")
    try:
        size = wintypes.DWORD()
        advapi.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))  # TokenUser
        buf = ctypes.create_string_buffer(size.value)
        if not advapi.GetTokenInformation(token, 1, buf, size, ctypes.byref(size)):
            raise OSError(ctypes.get_last_error(), "GetTokenInformation failed")
        sid_ptr = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]  # TOKEN_USER.User.Sid
        text = wintypes.LPWSTR()
        if not advapi.ConvertSidToStringSidW(sid_ptr, ctypes.byref(text)):
            raise OSError(ctypes.get_last_error(), "ConvertSidToStringSidW failed")
        try:
            return text.value
        finally:
            k32.LocalFree(text)
    finally:
        k32.CloseHandle(token)


def _win_set_owner_only_dacl(path: Path) -> None:
    """Replace the whole DACL with a protected one holding a single full-control
    ACE for the current user (inherited by children for a directory). Unlike
    ``icacls /inheritance:r /grant:r``, this also removes explicit ACEs such as
    the default-DACL entries for Administrators and SYSTEM."""
    import ctypes
    from ctypes import wintypes

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.ULONG)]
    advapi.SetFileSecurityW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p]
    k32.LocalFree.argtypes = [ctypes.c_void_p]

    inherit = "OICI" if path.is_dir() else ""
    sddl = f"D:P(A;{inherit};FA;;;{current_user_sid()})"
    sd = ctypes.c_void_p()
    if not advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ctypes.byref(sd), None):
        raise OSError(ctypes.get_last_error(), "ConvertStringSecurityDescriptorToSecurityDescriptorW failed")
    try:
        # DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION
        if not advapi.SetFileSecurityW(str(path), 0x00000004 | 0x80000000, sd):
            raise PermissionError(ctypes.get_last_error(), f"could not restrict permissions on {path.name}")
    finally:
        k32.LocalFree(sd)


def owner_only(path: Path) -> bool:
    """True if only the current user can access ``path`` (used by tests and startup checks)."""
    if sys.platform != "win32":
        return (path.stat().st_mode & 0o077) == 0
    result = subprocess.run(["icacls", str(path)], capture_output=True, text=True, check=False)
    aces = [line.split(str(path))[-1].strip() for line in result.stdout.splitlines() if ":(" in line]
    import getpass

    user = getpass.getuser().lower()
    return len(aces) == 1 and aces[0].lower().split(":(")[0].endswith("\\" + user) and "(I)" not in aces[0]


def restrict_to_owner(path: Path) -> None:
    """Make ``path`` accessible to the current user only."""
    if sys.platform == "win32":
        _win_set_owner_only_dacl(path)
    else:
        os.chmod(path, 0o700 if path.is_dir() else 0o600)


def _write_restricted(path: Path, token: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    os.close(fd)
    restrict_to_owner(path)  # lock down before any secret bytes exist in the file
    with open(path, "w", encoding="ascii") as handle:
        handle.write(token)


def _ensure_dir(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    restrict_to_owner(directory)


def load_or_create(home: Path) -> str:
    path = token_path(home)
    _ensure_dir(path.parent)
    if not path.exists():
        _write_restricted(path, secrets.token_urlsafe(TOKEN_BYTES))
    else:
        restrict_to_owner(path)  # repair permissions that were loosened after creation
    return read_token(path)


def read_token(path: Path) -> str:
    token = path.read_text(encoding="ascii").strip()
    if len(token) < _MIN_LEN:
        raise ValueError(f"{path.name} is malformed; delete it to regenerate")
    return token


def rotate(home: Path) -> None:
    """Replace the token atomically. Running servers pick it up on next request."""
    path = token_path(home)
    _ensure_dir(path.parent)
    temp = path.with_name(f".api_token.{secrets.token_hex(4)}.tmp")
    _write_restricted(temp, secrets.token_urlsafe(TOKEN_BYTES))
    os.replace(temp, path)


def main(argv: list[str] | None = None) -> int:
    """``python -m meridian.security.token_store {init|rotate|path}`` — never prints the token."""
    from meridian.config import get_settings

    command = (argv or sys.argv[1:] or ["path"])[0]
    home = get_settings().home
    if command == "init":
        load_or_create(home)
    elif command == "rotate":
        rotate(home)
    elif command != "path":
        print("usage: python -m meridian.security.token_store {init|rotate|path}", file=sys.stderr)
        return 2
    print(f"token file: {token_path(home)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
