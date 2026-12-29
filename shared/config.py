"""settings.yaml + .env → paths and settings. The code knows nothing about Hermes."""

from __future__ import annotations

import os
import pickle
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
SETTINGS_FILE = ROOT / "settings.yaml"

# .env never overrides a variable that is already set (tests set their own paths).
load_dotenv(ROOT / ".env", override=False)


class SettingMissing(RuntimeError):
    pass


class UnsafePath(RuntimeError):
    pass


# folder names that mean "this is a cloud-synced folder"
_CLOUD_PARTS = ("CloudStorage", "Google Drive", "My Drive")


_parsed: tuple[bytes, bytes] | None = None      # (the file's content, what it says)


def settings() -> dict:
    """What settings.yaml says now. The file is read every time, so a change is seen at once; only parsing it, the slow part, is
    skipped while the content is the same. Every caller gets a copy of its own: changing it changes nothing for the others."""
    global _parsed
    content = SETTINGS_FILE.read_bytes()
    kept = _parsed
    if kept is None or kept[0] != content:
        kept = _parsed = (content, pickle.dumps(yaml.safe_load(content)))
    return pickle.loads(kept[1])


def _refuse_drive(path: Path) -> None:
    """SQLite never goes in the Drive folder: sync can corrupt it (AGENTS.md, "Technical")."""
    full = path.resolve()
    inside = False
    if os.environ.get("DRIVE_DIR"):
        drive = Path(os.environ["DRIVE_DIR"]).expanduser().resolve()
        inside = full == drive or drive in full.parents
    cloud = any(part in _CLOUD_PARTS or part.startswith("GoogleDrive") for part in full.parts)
    if inside or cloud:
        raise UnsafePath(
            f"DATA_DIR {path} is inside Drive. SQLite never goes in Drive (sync can corrupt it); "
            "use ~/investment-agents-data."
        )


def data_dir() -> Path:
    value = os.environ.get("DATA_DIR") or settings()["paths"]["data_dir"]
    path = Path(value).expanduser()
    _refuse_drive(path)
    return path


def db_path() -> Path:
    return data_dir() / settings()["paths"]["database"]


def drive_dir() -> Path:
    """The Drive root `Investing/` on this machine (DRIVE_DIR in .env)."""
    value = os.environ.get("DRIVE_DIR")
    if not value:
        raise SettingMissing("DRIVE_DIR is not set in .env (the path of the Drive folder `Investing/`).")
    return Path(value).expanduser()
