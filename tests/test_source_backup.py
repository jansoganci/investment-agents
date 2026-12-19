"""Manual local bundles, using synthetic data only."""
import gzip
import hashlib
import importlib
import json
import sqlite3

import pytest

from shared import config, source_archive as archive


def rows(conn, table):
    return conn.execute(f'SELECT * FROM {table} ORDER BY id').fetchall()


@pytest.fixture
def recorded(db, env):
    run = db.execute("INSERT INTO runs(job,started_at,status) VALUES ('synthetic','2026-01-01','ok')").lastrowid
    db.commit()
    with archive.session(db, run_id=run, root=env['data'], code_sha='synthetic'):
        first = archive.record('synthetic', 'facts', {}, {'value': 7}, ticker='SYN')
        archive.record('synthetic', 'facts', {}, {'value': 7}, ticker='OTHER')
        archive.record('synthetic', 'raw', {}, b'\xffbody', representation='http_body_decoded')
        archive.record('synthetic', 'error', {}, None, status='error')
        archive.read(first)
        archive.use(first, origin='archive')  # explicit consumption, not fetch/inspection
    archive._install(env['data'], hashlib.sha256(b'orphan').hexdigest(), b'orphan')
    return db, env


@pytest.mark.parametrize('damage', ['missing', 'gzip', 'hash', 'length', 'path', 'symlink'])
def test_backup_rejects_bad_references_without_partial_result(recorded, tmp_path, damage):
    from shared import source_backup as backup
    db, env = recorded
    path, digest = db.execute("SELECT path,sha256 FROM source_records WHERE status='ok' LIMIT 1").fetchone()
    obj = env['data'] / path
    if damage == 'missing':
        obj.unlink()
    elif damage == 'gzip':
        obj.write_bytes(b'invalid gzip')
    elif damage == 'hash':
        obj.write_bytes(gzip.compress(b'different'))
    elif damage == 'length':
        db.execute('UPDATE source_records SET size_bytes=size_bytes+1 WHERE sha256=?', (digest,))
    elif damage == 'path':
        db.execute("UPDATE source_records SET path='../outside.gz' WHERE sha256=?", (digest,))
    else:
        outside = tmp_path / 'outside.gz'
        obj.rename(outside)
        obj.symlink_to(outside)
    db.commit()
    dest = tmp_path / 'bundle'
    with pytest.raises(backup.BackupError):
        backup.create_backup(dest, data_root=env['data'])
    assert not dest.exists()
    assert not list(tmp_path.glob('.source-backup-*'))


@pytest.mark.parametrize('damage', ['missing_object', 'object', 'missing_db', 'db', 'missing_manifest',
                                    'manifest', 'inventory', 'traversal', 'db_traversal', 'db_symlink'])
def test_restore_rejects_invalid_bundle_before_publication(recorded, tmp_path, damage):
    from shared import source_backup as backup
    bundle = backup.create_backup(tmp_path / 'bundle')
    manifest_path = bundle / 'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    obj = bundle / manifest['objects'][0]['path']
    database = bundle / manifest['database']['path']
    if damage == 'missing_object':
        obj.unlink()
    elif damage == 'object':
        obj.write_bytes(gzip.compress(b'wrong'))
    elif damage == 'missing_db':
        database.unlink()
    elif damage == 'db':
        database.write_bytes(b'not a database')
    elif damage == 'missing_manifest':
        manifest_path.unlink()
    elif damage == 'manifest':
        manifest_path.write_text('{')
    elif damage == 'inventory':
        manifest['objects'] = []
    elif damage == 'traversal':
        manifest['objects'][0]['path'] = '../outside.gz'
    elif damage == 'db_traversal':
        manifest['database']['path'] = '../outside.sqlite'
    else:
        outside = tmp_path / 'outside.sqlite'
        database.rename(outside)
        database.symlink_to(outside)
    if damage in ('inventory', 'traversal', 'db_traversal'):
        manifest_path.write_text(json.dumps(manifest))
    dest = tmp_path / 'restored'
    with pytest.raises(backup.BackupError):
        backup.restore_backup(bundle, dest)
    assert not dest.exists()
    assert not list(tmp_path.glob('.source-backup-*'))


@pytest.mark.parametrize('kind', ['overlap', 'restore_overlap', 'Drive', 'Dropbox', 'OneDrive - Personal',
                                  'iCloud', 'Mobile Documents', 'CloudStorage', 'symlink_parent'])
def test_refuses_nonlocal_or_overlapping_paths(recorded, tmp_path, kind):
    from shared import source_backup as backup
    db, env = recorded
    bundle = backup.create_backup(tmp_path / 'bundle')
    if kind == 'overlap':
        with pytest.raises(backup.BackupError):
            backup.create_backup(env['data'] / 'nested')
        assert not (env['data'] / 'nested').exists()
        return
    if kind == 'restore_overlap':
        with pytest.raises(backup.BackupError):
            backup.restore_backup(bundle, bundle / 'nested')
        assert not (bundle / 'nested').exists()
        return
    parent = env['drive'] if kind == 'Drive' else tmp_path / kind
    if kind == 'symlink_parent':
        parent.symlink_to(tmp_path, target_is_directory=True)
    else:
        parent.mkdir()
    for call in (lambda d: backup.create_backup(d), lambda d: backup.restore_backup(bundle, d)):
        dest = parent / 'new'
        with pytest.raises(backup.BackupError):
            call(dest)
        assert not dest.exists()


@pytest.mark.parametrize('operation', ['backup', 'restore'])
def test_refuses_existing_destination(recorded, tmp_path, operation):
    from shared import source_backup as backup
    bundle = backup.create_backup(tmp_path / 'bundle')
    dest = tmp_path / 'existing'
    dest.mkdir()
    marker = dest / 'keep'
    marker.write_text('untouched')
    with pytest.raises(backup.BackupError):
        backup.create_backup(dest) if operation == 'backup' else backup.restore_backup(bundle, dest)
    assert marker.read_text() == 'untouched'


def test_publication_is_atomic_no_clobber_even_for_empty_directory(tmp_path):
    from shared import source_backup as backup
    stage, dest = tmp_path / 'stage', tmp_path / 'dest'
    stage.mkdir()
    (stage / 'complete').write_text('complete')
    dest.mkdir()  # another process won after the preflight existence check
    with pytest.raises(OSError):
        backup._publish(stage, dest)
    assert list(dest.iterdir()) == []
    assert (stage / 'complete').read_text() == 'complete'
    dest.rmdir()
    backup._publish(stage, dest)
    assert (dest / 'complete').read_text() == 'complete'
    assert not stage.exists()


def test_module_cli_roundtrip_and_failure(recorded, tmp_path):
    import subprocess
    import sys
    bundle, dest = tmp_path / 'cli-bundle', tmp_path / 'cli-restored'
    for args in (['backup', '--destination', str(bundle)],
                 ['restore', '--source', str(bundle), '--destination', str(dest)]):
        result = subprocess.run([sys.executable, '-m', 'shared.source_backup', *args],
                                capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, result.stderr
    assert (dest / config.db_path().name).exists()
    refused = subprocess.run([sys.executable, '-m', 'shared.source_backup', 'backup', '--destination', str(bundle)],
                             capture_output=True, text=True, timeout=30)
    assert refused.returncode != 0 and 'failed' in refused.stderr


@pytest.mark.parametrize('damage', ['missing', 'corrupt', 'symlink', 'foreign_key'])
def test_backup_rejects_invalid_source_database(recorded, tmp_path, damage):
    from shared import source_backup as backup
    db, env = recorded
    database = config.db_path()
    if damage == 'foreign_key':
        db.execute('PRAGMA foreign_keys=OFF')
        db.execute('UPDATE source_uses SET record_id=999999')
        db.commit()
    else:
        db.close()
        if damage == 'missing':
            database.unlink()
        elif damage == 'corrupt':
            database.write_bytes(b'corrupt')
        else:
            outside = tmp_path / 'outside.sqlite'
            database.rename(outside)
            database.symlink_to(outside)
    dest = tmp_path / 'bundle'
    with pytest.raises(backup.BackupError):
        backup.create_backup(dest)
    assert not dest.exists()
    assert not list(tmp_path.glob('.source-backup-*'))


def test_snapshot_inventory_ignores_later_append(recorded, tmp_path, monkeypatch):
    from shared import source_backup as backup
    db, env = recorded
    original = backup._inventory
    before = rows(db, 'source_records')
    appended = []
    def later(path):
        if not appended:
            appended.append(True)
            with archive.session(db):
                archive.record('synthetic', 'later', {}, {'later': True})
        return original(path)
    monkeypatch.setattr(backup, '_inventory', later)
    bundle = backup.create_backup(tmp_path / 'bundle')
    with sqlite3.connect(bundle / config.db_path().name) as snapshot:
        assert rows(snapshot, 'source_records') == before
    assert len(rows(db, 'source_records')) == len(before) + 1
    assert len(json.loads((bundle / 'manifest.json').read_text())['objects']) == 2


@pytest.mark.parametrize('component', ['manifest', 'bucket', 'root'])
def test_restore_refuses_symlinks(recorded, tmp_path, component):
    from shared import source_backup as backup
    bundle = backup.create_backup(tmp_path / 'bundle')
    if component == 'manifest':
        target = bundle / 'manifest.json'
    elif component == 'bucket':
        obj = next(bundle.rglob('*.gz'))
        target = obj.parent
    else:
        target = bundle
    outside = tmp_path / 'moved'
    target.rename(outside)
    target.symlink_to(outside, target_is_directory=component != 'manifest')
    dest = tmp_path / 'restore'
    with pytest.raises(backup.BackupError):
        backup.restore_backup(bundle, dest)
    assert not dest.exists()


def test_restore_checks_database_even_if_checksum_is_updated(recorded, tmp_path):
    from shared import source_backup as backup
    bundle = backup.create_backup(tmp_path / 'bundle')
    manifest_path = bundle / 'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    database = bundle / manifest['database']['path']
    with sqlite3.connect(database) as conn:
        conn.execute('UPDATE source_uses SET record_id=999999')
    raw = database.read_bytes()
    manifest['database'].update(sha256=hashlib.sha256(raw).hexdigest(), size_bytes=len(raw))
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(backup.BackupError):
        backup.restore_backup(bundle, tmp_path / 'restore')


def test_roundtrip_preserves_database_objects_and_uses(recorded, tmp_path, monkeypatch):
    backup = importlib.import_module('shared.source_backup')
    db, env = recorded
    before = {t: rows(db, t) for t in ('runs', 'source_records', 'source_uses')}
    monkeypatch.setattr('shared.db.connect', lambda *a, **k: pytest.fail('write connection forbidden'))
    bundle = tmp_path / 'bundle'
    assert backup.create_backup(bundle) == bundle
    assert rows(db, 'source_uses') == before['source_uses']
    assert len(list(bundle.rglob('*.gz'))) == 2
    manifest = json.loads((bundle / 'manifest.json').read_text())
    assert len(manifest['objects']) == 2
    dest = tmp_path / 'restored'
    assert backup.restore_backup(bundle, dest) == dest
    with sqlite3.connect(dest / config.db_path().name) as restored:
        for table, expected in before.items():
            assert rows(restored, table) == expected
        assert restored.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert restored.execute('PRAGMA foreign_key_check').fetchall() == []
        for path, digest, size in restored.execute("SELECT path,sha256,size_bytes FROM source_records WHERE status='ok'"):
            raw = gzip.decompress((dest / path).read_bytes())
            assert hashlib.sha256(raw).hexdigest() == digest and len(raw) == size
