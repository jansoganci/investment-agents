"""A folder as package 7b-2 will make it, with small files for the model and the stand-ins of `fake_ml` for the libraries. For tests only."""

import hashlib
import json
import shutil
import sys
from pathlib import Path

from research_prototypes.agent5_reranker import models
from research_prototypes.agent5_reranker.worker import backend

FAKES = Path(__file__).parent / "fake_ml"


def config_of(key: str, **changed) -> bytes:
    known = backend.KNOWN[key]
    return json.dumps({"model_type": known.kind, "architectures": [known.architecture], "id2label": {"0": "x"}, **changed}).encode()


def libraries(folder: Path, versions: dict | None = None, **settings) -> Path:
    """The stand-ins with the papers of an installed package."""
    for name in ("torch", "transformers"):
        shutil.copytree(FAKES / name, folder / name, ignore=shutil.ignore_patterns("__pycache__"))
    (folder / "settings.json").write_text(json.dumps(settings))
    for name, version in (versions or backend.RUNTIME).items():
        (folder / f"{name}-{version}.dist-info").mkdir()
        (folder / f"{name}-{version}.dist-info" / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n")
    return folder


def model_files(folder: Path, key: str, monkeypatch, config: bytes | None = None) -> Path:
    """Small files under the pinned names, and their checksums in place of the real ones."""
    folder.mkdir(parents=True)
    sums = {}
    for name in models.MODELS[key].files:
        content = (config or config_of(key)) if name == "config.json" else f"{key} {name}".encode()
        (folder / name).write_bytes(content)
        sums[name] = "sha256:" + hashlib.sha256(content).hexdigest()
    old = models.MODELS[key]
    monkeypatch.setitem(models.MODELS, key, models.Model(key, old.repository, old.revision, old.precision, old.device, sums))
    return folder


def runtime(folder: Path, monkeypatch, keys="E", **settings) -> Path:
    """An environment that Python takes for a virtual one."""
    env = folder / "env"
    site = env / "lib" / f"python{sys.version_info[0]}.{sys.version_info[1]}" / "site-packages"
    (env / "bin").mkdir(parents=True)
    site.mkdir(parents=True)
    base = Path(sys._base_executable).resolve()
    (env / "bin" / "python").symlink_to(base)
    (env / "pyvenv.cfg").write_text(f"home = {base.parent}\ninclude-system-site-packages = false\n")
    libraries(site, **settings)
    for key in keys:
        model_files(folder / "models" / key, key, monkeypatch)
    return folder
