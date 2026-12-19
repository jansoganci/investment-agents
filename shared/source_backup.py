"""Manual offline-local source bundles; never called by the nightly DB backup.

Arbitrary custom sync folders cannot be detected: choose an offline local path.
No uploads, pruning, retention policy, migrations, or source-use writes occur.
"""
from contextlib import closing, contextmanager
from pathlib import Path
import ctypes
import hashlib
import json
import os
import shutil
import sqlite3
import stat
import sys
import tempfile

from shared import config, source_archive as archive


class BackupError(RuntimeError):
    """Bundle creation/validation failed; no complete result was published."""


def _path(value):
    path = Path(value).expanduser()
    if '..' in path.parts:
        raise BackupError('parent traversal is forbidden')
    path = path.absolute()
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise BackupError('symlinks are forbidden')
    config._refuse_drive(path)
    if any(p.lower().startswith(('dropbox', 'onedrive', 'icloud'))
           or p.lower() == 'mobile documents' for p in path.parts):
        raise BackupError('cloud-synced paths are forbidden')
    return path


def _readonly(path):
    _path(path)
    return sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)


def _inventory(path):
    with closing(_readonly(path)) as conn:
        if conn.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise BackupError('database integrity check failed')
        if conn.execute('PRAGMA foreign_key_check').fetchall():
            raise BackupError('database foreign key check failed')
        records = conn.execute("SELECT DISTINCT path,sha256,size_bytes FROM source_records WHERE status='ok' ORDER BY path").fetchall()
    result = [dict(path=p, sha256=h, size_bytes=s) for p, h, s in records]
    for item in result:
        if (item['path'] != archive._relative(item['sha256'])
                or type(item['size_bytes']) is not int or item['size_bytes'] < 0):
            raise BackupError('invalid object inventory')
    if len({i['path'] for i in result}) != len(result):
        raise BackupError('conflicting object inventory')
    return result


def _file(path):
    _path(path)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise BackupError('expected a regular file')
        return stream.read()


def _checksum(path):
    raw = _file(path)
    return dict(path=path.name, sha256=hashlib.sha256(raw).hexdigest(), size_bytes=len(raw))


def _objects(source, destination, objects):
    for item in objects:
        digest, size = item['sha256'], item['size_bytes']
        with archive._object_dir(source, digest) as (directory, name):
            raw = archive._verified(directory, name, digest, size)
        archive._install(destination, digest, raw)


def _validate(bundle):
    manifest = json.loads(_file(bundle / 'manifest.json'))
    if set(manifest) != {'version', 'database', 'objects'} or manifest['version'] != 1:
        raise BackupError('invalid manifest')
    name = manifest['database']['path']
    if not isinstance(name, str) or name in ('', '.', '..', 'manifest.json') or Path(name).name != name or '\\' in name:
        raise BackupError('invalid database name')
    database = bundle / name
    if _checksum(database) != manifest['database']:
        raise BackupError('database checksum mismatch')
    if _inventory(database) != manifest['objects']:
        raise BackupError('database inventory mismatch')
    return manifest


def _publish(stage, destination):
    """Atomic directory rename, refusing even a racing empty destination."""
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == 'darwin':
        rename = libc.renamex_np
        rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        result = rename(os.fsencode(stage), os.fsencode(destination), 4)  # RENAME_EXCL
    elif sys.platform.startswith('linux'):
        rename = libc.renameat2
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        result = rename(-100, os.fsencode(stage), -100, os.fsencode(destination), 1)  # NOREPLACE
    else:
        raise BackupError('atomic no-clobber publication requires macOS or Linux')
    if result:
        raise OSError(ctypes.get_errno(), 'bundle publication failed')


@contextmanager
def _staging(destination):
    stage = Path(tempfile.mkdtemp(prefix='.source-backup-', dir=destination.parent))
    try:
        yield stage
        if destination.exists() or destination.is_symlink():
            raise BackupError('destination already exists')
        _publish(stage, destination)
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def _destination(source, destination):
    if destination.exists() or destination.is_symlink():
        raise BackupError('destination already exists')
    if source == destination or source in destination.parents or destination in source.parents:
        raise BackupError('source and destination overlap')


def create_backup(destination, *, data_root=None):
    """Snapshot the full read-only DB first, then its referenced unique objects."""
    try:
        root = _path(data_root if data_root is not None else config.data_dir())
        destination = _path(destination)
        _destination(root, destination)
        with _staging(destination) as stage:
            database = stage / config.db_path().name
            with closing(_readonly(root / database.name)) as source, closing(sqlite3.connect(database)) as target:
                source.backup(target)
            objects = _inventory(database)
            _objects(root, stage, objects)
            (stage / 'manifest.json').write_text(json.dumps(dict(version=1, database=_checksum(database), objects=objects)), encoding='utf-8')
            _validate(stage)
        return destination
    except Exception:
        raise BackupError('local source backup failed') from None


def restore_backup(bundle, destination):
    """Verify and restore a bundle into a new, offline local data directory."""
    try:
        bundle, destination = _path(bundle), _path(destination)
        _destination(bundle, destination)
        manifest = _validate(bundle)
        with _staging(destination) as stage:
            name = manifest['database']['path']
            (stage / name).write_bytes(_file(bundle / name))
            if _checksum(stage / name) != manifest['database'] or _inventory(stage / name) != manifest['objects']:
                raise BackupError('restored database differs')
            _objects(bundle, stage, manifest['objects'])
        return destination
    except Exception:
        raise BackupError('local source restore failed') from None


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('backup').add_argument('--destination', required=True)
    restore = commands.add_parser('restore')
    restore.add_argument('--source', required=True)
    restore.add_argument('--destination', required=True)
    args = parser.parse_args(argv)
    try:
        result = (create_backup(args.destination) if args.command == 'backup'
                  else restore_backup(args.source, args.destination))
    except BackupError as exc:
        parser.exit(1, str(exc) + '\n')
    print(result)


if __name__ == '__main__':
    main()
