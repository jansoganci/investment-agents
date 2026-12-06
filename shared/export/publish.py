"""Publishing the export to Decision Desk (docs/PUBLISH_PLAN.md section 2).

Copies the JSON files of `drive.export_dir()` into the decision-desk clone's `veri/analiz/candidates/` (and `cards/latest.json`
and the weekly card files into `veri/analiz/cards/`), runs Decision Desk's own check, commits and pushes to `main`. Silent when nothing changed. Reads no database: only the files the exporter wrote, each checked
again against `allowlist`. Never forces, never resets the remote, never touches a file outside those two folders."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from shared import config, drive
from shared.export import allowlist, cards, weeks

BOT_NAME = "investment-agents export"
BOT_EMAIL = "export@investment-agents.invalid"   # never the owner's name or e-mail (decision-desk PLAN.md)


class PublishError(Exception):
    pass


def _settings() -> dict:
    return config.settings().get("export") or {}


def clone_dir() -> Path:
    p = Path(_settings().get("publish_clone", "decision-desk-publish")).expanduser()
    return p if p.is_absolute() else config.data_dir() / p


def target() -> str:
    return _settings().get("publish_path", "veri/analiz/candidates").strip("/")


def cards_target() -> str:
    """Where the card files go: next to the weekly folder (decision-desk AJAN_PLANI.md)."""
    default = str(Path(target()).parent / "cards")
    return _settings().get("publish_cards_path", default).strip("/")


def read_cards() -> dict[str, dict]:
    """name → card document (weekly files and latest.json), each checked again; an unknown file name stops the run."""
    folder = cards.folder()
    if not folder.is_dir():
        return {}
    docs = {}
    for p in sorted(folder.glob("*.json")):
        if p.name != "latest.json" and not weeks.WEEK_RE.match(p.stem):
            raise PublishError(f"unexpected file in the cards folder: {p.name}")
        doc = json.loads(p.read_text(encoding="utf-8"))
        try:
            allowlist.check_cards(doc)
        except allowlist.ExportError as exc:
            raise PublishError(f"cards/{p.name}: {exc}") from exc
        if p.name != "latest.json" and doc["week"] != p.stem:
            raise PublishError(f"cards/{p.name} holds week {doc['week']}")
        docs[p.name] = doc
    return docs


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    cmd = ["git", "-c", f"user.name={BOT_NAME}", "-c", f"user.email={BOT_EMAIL}", "-C", str(repo), *args]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if check and res.returncode != 0:
        raise PublishError(f"git {args[0]} failed: {_first_line(res.stderr or res.stdout)}")
    return res


def _first_line(text: str) -> str:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return lines[0][:300] if lines else "no output"


def read_export() -> dict[str, dict]:
    """name → document, every file checked again; an unknown file name stops the run."""
    folder = drive.export_dir()
    if not folder.is_dir():
        return {}
    docs = {}
    for p in sorted(folder.glob("*.json")):
        doc = json.loads(p.read_text(encoding="utf-8"))
        try:
            if p.name == "index.json":
                allowlist.check_index(doc)
            elif p.name == "latest.json" or weeks.WEEK_RE.match(p.stem):
                allowlist.check(doc)
                if p.name != "latest.json" and doc["week"] != p.stem:
                    raise PublishError(f"{p.name} holds week {doc['week']}")
            else:
                raise PublishError(f"unexpected file in the export folder: {p.name}")
        except allowlist.ExportError as exc:
            raise PublishError(f"{p.name}: {exc}") from exc
        docs[p.name] = doc
    return docs


def _copy(docs: dict[str, dict], folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, doc in docs.items():
        dest = folder / name
        tmp = folder / f".{name}.tmp"
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, dest)


def _restore(repo: Path, path: str) -> None:
    _git(repo, "reset", "-q", "--", path, check=False)
    _git(repo, "checkout", "--", path, check=False)
    _git(repo, "clean", "-fdq", "--", path, check=False)


def _ahead(repo: Path) -> int:
    res = _git(repo, "rev-list", "--count", "origin/main..HEAD")
    return int(res.stdout.strip() or 0)


def _check(repo: Path) -> None:
    cmd = list(_settings().get("publish_check") or ["node", "araclar/dogrula.mjs"])
    try:
        res = subprocess.run(cmd, cwd=repo, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise PublishError(f"Decision Desk check could not start ({cmd[0]} not found; set export.publish_check)") from exc
    if res.returncode != 0:
        out = res.stdout + "\n" + res.stderr
        errors = [ln for ln in out.splitlines() if ln.startswith("hata:")]   # dogrula prints a count first, then "hata: …" lines
        raise PublishError(f"Decision Desk check failed: {_first_line(errors[0] if errors else out)}")


def _message(docs: dict[str, dict], names: list[str]) -> str:
    card = [n for n in names if "/cards/" in f"/{n}"]
    changed = sorted((Path(n).stem for n in names if n not in card and weeks.WEEK_RE.match(Path(n).stem)), key=weeks.monday)
    if not changed:
        if card and not any(Path(n).name == "index.json" for n in names):
            return "veri: ajan kartları"
        return "veri: yatırım analizi dizini"
    if len(changed) == 1:
        doc = docs.get(f"{changed[0]}.json") or {}
        return f"veri: yatırım analizi {changed[0]} ({'final' if doc.get('final') else 'geçici'})"
    return f"veri: yatırım analizi {changed[0]}…{changed[-1]} ({len(changed)} hafta)"


def _sync(repo: Path) -> None:
    """Bring the clone up to `origin/main`; a local data commit not yet pushed is replayed on top (it is ours and unshared)."""
    _git(repo, "fetch", "-q", "origin", "main")
    res = _git(repo, "rebase", "-q", "origin/main", check=False)
    if res.returncode != 0:
        _git(repo, "rebase", "--abort", check=False)
        raise PublishError(f"the decision-desk clone cannot follow origin/main: {_first_line(res.stderr or res.stdout)}")


def publish() -> str | None:
    """None when all is well (pushed, or nothing to push). Raises PublishError with one line otherwise."""
    docs, card_docs = read_export(), read_cards()
    if not docs and not card_docs:
        return None
    repo, path, cpath = clone_dir(), target(), cards_target()
    if not (repo / ".git").exists():
        raise PublishError(f"no decision-desk clone at {repo} (docs/PUBLISH_PLAN.md section 4)")
    if _git(repo, "status", "--porcelain").stdout.strip():
        raise PublishError(f"the decision-desk clone at {repo} has local changes; it is never edited by hand")
    if _git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() != "main":
        raise PublishError("the decision-desk clone is not on main")
    _sync(repo)

    folders = [path]
    if docs:
        _copy(docs, repo / path)
    if card_docs:
        _copy(card_docs, repo / cpath)
        folders.append(cpath)
    _git(repo, "add", "--", *[f for f in folders if (repo / f).exists()])
    staged = [n for n in _git(repo, "diff", "--cached", "--name-only").stdout.splitlines() if n]
    if not staged and not _ahead(repo):
        return None

    def inside(n: str) -> bool:
        return any(n.startswith(f + "/") and n.endswith(".json") and "/" not in n[len(f) + 1:] for f in folders)

    bad = [n for n in staged if not inside(n)]
    if bad:
        for f in folders:
            _restore(repo, f)
        raise PublishError(f"refused: a change outside {' and '.join(f + '/' for f in folders)} ({bad[0]})")
    if staged:
        try:
            _check(repo)
        except PublishError:
            for f in folders:
                _restore(repo, f)
            raise
        _git(repo, "commit", "-q", "-m", _message(docs, staged))

    for attempt in (1, 2):
        res = _git(repo, "push", "-q", "origin", "HEAD:main", check=False)
        if res.returncode == 0:
            return None
        if attempt == 2:
            break
        _sync(repo)
        _check(repo)
    raise PublishError(f"push refused, the commit waits for the next run: {_first_line(res.stderr or res.stdout)}")
