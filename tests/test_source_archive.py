"""Synthetic-only tests for local source provenance and immutable objects."""
import importlib
import json
import pytest

from shared import db as dbmod
from shared.db import migrations


def test_migration_18_to_19_preserves_old_rows(env):
    env['data'].mkdir(parents=True)
    conn = dbmod._open(env['data'] / 'old.sqlite')
    try:
        dbmod.upgrade(conn, [(n, sql) for n, sql in migrations.STEPS if n <= 18])
        conn.execute("INSERT INTO stocks(ticker,status,created_at) VALUES ('SYN','candidate','2026-01-01T00:00:00Z')")
        conn.execute("INSERT INTO runs(job,started_at,status) VALUES ('synthetic','2026-01-01T00:00:00Z','ok')")
        conn.execute("INSERT INTO prices(symbol,date,close,created_at) VALUES ('SYN','2026-01-01',12,'2026-01-02T00:00:00Z')")
        conn.commit()
        before = {name: conn.execute(f'SELECT * FROM {name}').fetchall()
                  for name in dbmod.tables(conn)}
        view = conn.execute('SELECT * FROM prices_effective').fetchall()
        to_19 = [(n, sql) for n, sql in migrations.STEPS if n <= 19]
        assert dbmod.upgrade(conn, to_19) == [19]
        assert dbmod.version(conn) == 19
        for name, rows in before.items():
            assert conn.execute(f'SELECT * FROM {name}').fetchall() == rows
        assert conn.execute('SELECT * FROM prices_effective').fetchall() == view
        assert {'source_records', 'source_uses'} <= set(dbmod.tables(conn))
        assert conn.execute('PRAGMA foreign_key_check').fetchall() == []
        assert dbmod.upgrade(conn, to_19) == []
    finally:
        conn.close()


def test_disabled_record_and_identity_do_not_touch_storage(env, monkeypatch):
    archive = importlib.import_module('shared.source_archive')
    def forbidden(*args, **kwargs):
        raise AssertionError('disabled archive touched storage')
    monkeypatch.setattr(dbmod, 'connect', forbidden)
    with archive.identity(ticker='SYN'):
        assert archive.record('synthetic', 'facts', {}, {'value': 1}) is None
    assert not env['data'].exists()


def rows(conn, table):
    cursor = conn.execute(f'SELECT * FROM {table} ORDER BY id')
    return [dict(zip([col[0] for col in cursor.description], row)) for row in cursor]


def test_round_trip_deduplicates_content_not_fetch_events(db, env):
    import gzip
    import hashlib
    from pathlib import Path
    from shared import source_archive as archive
    with archive.session(db, root=env['data'], code_sha='synthetic-sha'):
        first = archive.record('synthetic', 'facts', {'endpoint': 'facts'}, {'z': 2, 'a': 'ş'})
        second = archive.record('synthetic', 'facts', {}, {'a': 'ş', 'z': 2})
        third = archive.record('synthetic', 'facts', {}, {'z': 3})
        assert archive.read(first) == {'a': 'ş', 'z': 2}
    events = rows(db, 'source_records')
    assert [e['id'] for e in events] == [first, second, third]
    assert events[0]['sha256'] == events[1]['sha256'] != events[2]['sha256']
    raw = json.dumps({'a': 'ş', 'z': 2}, sort_keys=True, ensure_ascii=False,
                     separators=(',', ':'), allow_nan=False).encode('utf-8')
    digest = hashlib.sha256(raw).hexdigest()
    assert events[0]['sha256'] == digest
    assert events[0]['path'] == f'source_archive/{digest[:2]}/{digest}.gz'
    assert not Path(events[0]['path']).is_absolute()
    obj = env['data'] / events[0]['path']
    assert gzip.decompress(obj.read_bytes()) == raw
    assert obj.read_bytes()[4:8] == b'\x00' * 4
    assert len(list((env['data'] / 'source_archive').rglob('*.gz'))) == 2
    assert all(e['created_at'].endswith('Z') and e['fetched_at'].endswith('Z') for e in events)
    assert all(e['code_sha'] == 'synthetic-sha' for e in events)
    assert all(e['code_dirty'] in (0, 1) for e in events)
    assert rows(db, 'source_uses') == []  # fetches and inspection are not consumption
    assert not db.in_transaction
    assert archive.read(first, conn=db) == {'a': 'ş', 'z': 2}


def test_fetch_and_inspection_are_not_analysis_use(db):
    from shared import source_archive as archive
    run = db.execute("INSERT INTO runs(job,started_at,status) VALUES ('analysis','2026-12-19T00:00:00Z','running')").lastrowid
    db.commit()
    with archive.session(db, run):
        first = archive.record('sec', 'companyfacts', {}, {'cik': 1})
        assert archive.read(first) == {'cik': 1}  # inspection only
        assert rows(db, 'source_uses') == []
        archive.use(first, role='facts_input')
    uses = rows(db, 'source_uses')
    assert len(uses) == 1
    assert (uses[0]['record_id'], uses[0]['run_id'], uses[0]['role']) == (first, run, 'facts_input')
    assert len(rows(db, 'source_records')) == 1


def test_capture_does_not_mix_records_from_nested_sessions(db, env):
    from shared import source_archive as archive
    with archive.session(db):
        with archive.capture() as outer:
            first = archive.record('test', 'outer', {}, 1)
            with archive.session(db, root=env['data'] / 'nested'):
                archive.record('test', 'nested', {}, 2)
        assert outer == [first]


def test_run_links_dates_identity_and_raw_bytes(db, env):
    from shared import source_archive as archive
    stock = db.execute("INSERT INTO stocks(ticker,status,created_at) VALUES ('SYN','candidate','2026-01-01T00:00:00Z')").lastrowid
    run = db.execute("INSERT INTO runs(job,started_at,status) VALUES ('synthetic','2026-01-01T00:00:00Z','running')").lastrowid
    db.commit()
    assert not archive.is_active()
    with archive.session(db, run):
        assert archive.is_active()
        with archive.identity(ticker='SYN', cik='0000001234', stock_id=stock):
            first = archive.record('synthetic', 'filing', {}, b'\xffbody', representation='http_body_decoded',
                                   source_date='2026-01-02', period_end='2025-12-31', trading_date='2026-01-01')
            archive.record('synthetic', 'fx', {}, {'close': 2}, ticker='USDTRY=X', origin='database')
            with archive.identity(ticker='OTHER'):
                archive.record('synthetic', 'other', {}, 3, origin='cache')
            archive.record('synthetic', 'restored', {}, 4, origin='derived')
        archive.record('synthetic', 'none', {}, 5, origin='provided')
        assert archive.read(first) == b'\xffbody'
        archive.use(first, origin='archive')
    assert not archive.is_active()
    events = rows(db, 'source_records')
    assert all(e['run_id'] == run for e in events)
    assert (events[0]['ticker'], events[0]['cik'], events[0]['stock_id']) == ('SYN', '0000001234', stock)
    assert (events[1]['ticker'], events[1]['cik'], events[1]['stock_id']) == ('USDTRY=X', None, None)
    assert (events[2]['ticker'], events[2]['cik'], events[2]['stock_id']) == ('OTHER', None, None)
    assert events[3]['stock_id'] == stock
    assert events[4]['stock_id'] is None
    assert (events[0]['source_date'], events[0]['period_end'], events[0]['trading_date']) == ('2026-01-02','2025-12-31','2026-01-01')
    assert all(e['fetched_at'] is None for e in events[1:])
    assert all(e['source_date'] is None for e in events[1:])
    assert all(e['code_sha'] and e['code_dirty'] in (0, 1) for e in events)
    uses = rows(db, 'source_uses')
    assert len(uses) == 1
    assert uses[-1]['record_id'] == first and uses[-1]['origin'] == 'archive'
    assert uses[-1]['role'] == 'filing' and uses[-1]['run_id'] == run
    # Replay in another run adds a use, never another fetch event.
    later = db.execute("INSERT INTO runs(job,started_at,status) VALUES ('later','2026-02-01T00:00:00Z','running')").lastrowid
    db.commit()
    with archive.session(db, later):
        assert archive.read(first) == b'\xffbody'
        archive.use(first, origin='archive')
    assert len(rows(db, 'source_records')) == 5
    assert rows(db, 'source_uses')[-1]['run_id'] == later


def test_metadata_privacy_and_error_only_records(db, env):
    from shared import source_archive as archive
    request = {'url': 'https://user:pw@example.test/data?api_key=topsecret#private',
               'headers': {'Authorization': 'Bearer hidden', 'X-Api-Key': 'hidden2', 'Accept': 'json'},
               'params': [{'access_token': 'hidden3', 'ticker': 'SYN'}],
               'nested': {'clientSecret': 'hidden4', 'password': 'hidden5', 'cookie': 'hidden6'},
               'referer': 'https://u:p@example.test/from?a=b#c'}
    with archive.session(db):
        archive.record('synthetic', 'facts', request, {'value': 1})
        error_id = archive.record('synthetic', 'failed', request, None, status='error',
                                  error=ValueError('raw-message topsecret https://u:p@example.test/?key=secret'))
        archive.record('synthetic', 'http-error', {}, None, status='error',
                       error={'type': 'HTTPError', 'code': 429, 'message': 'hidden7', 'url': 'hidden8'})
    events = rows(db, 'source_records')
    metadata = json.dumps(events)
    for secret in ('topsecret', 'hidden', 'raw-message', 'user:pw', 'u:p', 'api_key=', '?a=b', '#private'):
        assert secret not in metadata
    safe = json.loads(events[0]['request'])
    assert safe['url'] == 'https://example.test/data'
    assert safe['headers']['Accept'] == 'json'
    assert safe['params'][0]['ticker'] == 'SYN'
    assert json.loads(events[1]['error']) == {'type': 'ValueError'}
    assert json.loads(events[2]['error']) == {'type': 'HTTPError', 'code': 429}
    assert events[1]['id'] == error_id
    for e in events[1:]:
        assert e['status'] == 'error' and e['sha256'] is None and e['path'] is None and e['size_bytes'] is None
    assert rows(db, 'source_uses') == []
    assert len(list((env['data'] / 'source_archive').rglob('*.gz'))) == 1


def test_rejects_unowned_transactions_without_committing_or_rolling_back(db):
    from shared import source_archive as archive
    db.execute("INSERT INTO stocks(ticker,status,created_at) VALUES ('UNCOMMITTED','candidate','2026-01-01T00:00:00Z')")
    with pytest.raises(archive.ArchiveError):
        with archive.session(db):
            pass
    assert db.in_transaction
    db.rollback()
    with archive.session(db):
        first = archive.record('synthetic', 'facts', {}, 1)
        db.execute("INSERT INTO stocks(ticker,status,created_at) VALUES ('UNCOMMITTED','candidate','2026-01-01T00:00:00Z')")
        with pytest.raises(archive.ArchiveError):
            archive.record('synthetic', 'facts', {}, 2)
        with pytest.raises(archive.ArchiveError):
            archive.read(first)
        assert db.in_transaction
        assert db.execute("SELECT count(*) FROM stocks WHERE ticker='UNCOMMITTED'").fetchone()[0] == 1
        db.rollback()
    assert len(rows(db, 'source_records')) == 1
    assert rows(db, 'source_uses') == []


def test_metadata_failure_rolls_back_only_archive_transaction(db):
    from shared import source_archive as archive
    with archive.session(db, run_id=999999):
        with pytest.raises(archive.ArchiveError):
            archive.record('synthetic', 'facts', {}, 1)
    assert not db.in_transaction
    assert rows(db, 'source_records') == []
    assert rows(db, 'source_uses') == []


@pytest.mark.parametrize('damage', ['hash', 'gzip', 'missing', 'size', 'path', 'absolute', 'symlink', 'representation'])
def test_reads_verify_integrity_and_containment_without_reuse_on_failure(db, env, damage):
    import gzip
    from shared import source_archive as archive
    with archive.session(db):
        ident = archive.record('synthetic', 'facts', {}, {'value': 1})
        item = rows(db, 'source_records')[0]
        obj = env['data'] / item['path']
        if damage == 'hash':
            obj.write_bytes(gzip.compress(b'{"value":2}', mtime=0))
        elif damage == 'gzip':
            obj.write_bytes(b'not-gzip')
        elif damage == 'missing':
            obj.unlink()
        elif damage == 'size':
            db.execute('UPDATE source_records SET size_bytes=999 WHERE id=?', (ident,))
        elif damage in ('path', 'absolute'):
            other = env['data'].parent / 'outside.gz'
            other.write_bytes(obj.read_bytes())
            db.execute('UPDATE source_records SET path=? WHERE id=?',
                       ('../outside.gz' if damage == 'path' else str(other), ident))
        elif damage == 'symlink':
            outside = env['data'].parent / 'outside.gz'
            obj.rename(outside)
            obj.symlink_to(outside)
        elif damage == 'representation':
            db.execute('PRAGMA ignore_check_constraints=ON')
            db.execute("UPDATE source_records SET representation='unknown' WHERE id=?", (ident,))
        db.commit()
        with pytest.raises(archive.ArchiveError):
            archive.read(ident)
    assert rows(db, 'source_uses') == []


def test_read_unknown_and_error_only_records_raise_archive_error(db):
    from shared import source_archive as archive
    with archive.session(db):
        ident = archive.record('synthetic', 'failed', {}, None, status='error', error={'type': 'HTTPError', 'code': 503})
        with pytest.raises(archive.ArchiveError):
            archive.read(ident)
        with pytest.raises(archive.ArchiveError):
            archive.read(9999)
    assert rows(db, 'source_uses') == []


@pytest.mark.parametrize('stage', ['link', 'fsync', 'compress'])
def test_atomic_storage_failure_has_error_event_no_success_or_partial_object(db, env, monkeypatch, stage):
    from shared import source_archive as archive
    def fail(*args, **kwargs):
        raise OSError('secret simulated storage failure')
    target = archive.gzip if stage == 'compress' else archive.os
    attribute = 'compress' if stage == 'compress' else stage
    monkeypatch.setattr(target, attribute, fail)
    with archive.session(db):
        with pytest.raises(archive.ArchiveError, match='archive') as exc:
            archive.record('synthetic', 'facts', {}, {'value': 1})
    assert 'secret' not in str(exc.value)
    events = rows(db, 'source_records')
    assert len(events) == 1 and events[0]['status'] == 'error'
    assert events[0]['sha256'] is None and events[0]['path'] is None
    assert json.loads(events[0]['error'])['type'] == 'OSError'
    assert rows(db, 'source_uses') == []
    assert list((env['data'] / 'source_archive').rglob('*.gz')) == []
    assert list((env['data'] / 'source_archive').rglob('.tmp-*')) == []


def test_existing_corrupt_object_is_never_overwritten(db, env):
    from shared import source_archive as archive
    with archive.session(db):
        archive.record('synthetic', 'facts', {}, {'value': 1})
        obj = env['data'] / rows(db, 'source_records')[0]['path']
        obj.write_bytes(b'corrupt-object')
        with pytest.raises(archive.ArchiveError):
            archive.record('synthetic', 'facts', {}, {'value': 1})
    assert obj.read_bytes() == b'corrupt-object'
    assert [e['status'] for e in rows(db, 'source_records')] == ['ok', 'error']
    assert rows(db, 'source_uses') == []


def test_atomic_collision_verifies_other_writers_object(db, env, monkeypatch):
    from shared import source_archive as archive
    real_link = archive.os.link
    calls = []
    def race(src, dst, **kwargs):
        calls.append(dst)
        fd = archive.os.open(dst, archive.os.O_WRONLY | archive.os.O_CREAT | archive.os.O_EXCL,
                             0o600, dir_fd=kwargs['dst_dir_fd'])
        with archive.os.fdopen(fd, 'wb') as stream:
            stream.write(archive.gzip.compress(b'{"value":1}', mtime=0))
        return real_link(src, dst, **kwargs)
    monkeypatch.setattr(archive.os, 'link', race)
    with archive.session(db):
        ident = archive.record('synthetic', 'facts', {}, {'value': 1})
        assert archive.read(ident) == {'value': 1}
    assert len(calls) == 1
    assert list((env['data'] / 'source_archive').rglob('.tmp-*')) == []


@pytest.mark.parametrize('component', ['source_archive', 'bucket'])
def test_writes_refuse_symlink_directories(db, env, component):
    import hashlib
    from shared import source_archive as archive
    digest = hashlib.sha256(b'1').hexdigest()
    outside = env['data'].parent / 'outside'
    outside.mkdir()
    location = env['data'] / 'source_archive'
    if component == 'bucket':
        location.mkdir()
        location = location / digest[:2]
    location.symlink_to(outside, target_is_directory=True)
    with archive.session(db):
        with pytest.raises(archive.ArchiveError):
            archive.record('synthetic', 'facts', {}, 1)
    assert list(outside.iterdir()) == []
    assert [e['status'] for e in rows(db, 'source_records')] == ['error']


@pytest.mark.parametrize('kwargs,payload', [
    ({'origin': 'guessed'}, 1),
    ({'representation': 'unknown'}, 1),
    ({'representation': 'http_body_decoded'}, 'not bytes'),
    ({'status': 'unknown'}, 1),
    ({'status': 'error'}, {'not': 'error-only'}),
    ({}, float('nan')),
    ({}, {1: 'not a JSON string key'}),
    ({}, (1, 2)),
])
def test_invalid_inputs_raise_archive_error_before_any_object_write(db, env, kwargs, payload):
    from shared import source_archive as archive
    with archive.session(db):
        with pytest.raises(archive.ArchiveError):
            archive.record('synthetic', 'facts', {}, payload, **kwargs)
    assert list((env['data'] / 'source_archive').rglob('*.gz')) == []
    assert rows(db, 'source_uses') == []
    assert not db.in_transaction


def test_bad_request_metadata_is_wrapped_without_secret_message(db, env):
    from shared import source_archive as archive
    with archive.session(db):
        with pytest.raises(archive.ArchiveError):
            archive.record('synthetic', 'facts', {'bad': object()}, 1)
    assert list((env['data'] / 'source_archive').rglob('*.gz')) == []


def test_privacy_redacts_authentication_and_generic_keys(db):
    from shared import source_archive as archive
    with archive.session(db):
        archive.record('synthetic', 'facts', {'auth': 'hidden', 'Authentication': 'hidden',
                       'key': 'hidden', 'url': '//u:p@example.test/path?secret=x#fragment'}, 1)
    request = json.loads(rows(db, 'source_records')[0]['request'])
    assert 'hidden' not in json.dumps(request)
    assert request['url'] == '//example.test/path'


def test_empty_raw_payload_still_requires_a_valid_gzip_container(db, env):
    from shared import source_archive as archive
    with archive.session(db):
        ident = archive.record('synthetic', 'empty', {}, b'', representation='http_body_decoded')
        assert archive.read(ident) == b''
        obj = env['data'] / rows(db, 'source_records')[0]['path']
        obj.write_bytes(b'')
        with pytest.raises(archive.ArchiveError):
            archive.read(ident)


def test_invalid_json_representation_errors_even_when_hash_matches(db):
    from shared import source_archive as archive
    with archive.session(db):
        ident = archive.record('synthetic', 'raw', {}, b'NaN', representation='http_body_decoded')
        db.execute("UPDATE source_records SET representation='application_json' WHERE id=?", (ident,))
        db.commit()
        with pytest.raises(archive.ArchiveError):
            archive.read(ident)


def test_unavailable_read_database_is_archive_error(env):
    from shared import source_archive as archive
    with pytest.raises(archive.ArchiveError):
        archive.read(1)


def test_reuse_rejects_a_different_metadata_connection(db, env):
    import sqlite3
    from shared import source_archive as archive
    with archive.session(db):
        ident = archive.record('synthetic', 'facts', {}, {'value': 1})
    alternate = sqlite3.connect(':memory:')
    db.backup(alternate)
    try:
        with archive.session(db):
            with pytest.raises(archive.ArchiveError):
                archive.read(ident, conn=alternate)
        assert rows(db, 'source_uses') == []
    finally:
        alternate.close()


def test_nested_session_and_identity_restore_after_error(db, env):
    from contextvars import Context
    from shared import source_archive as archive
    alternate_root = env['data'] / 'alternate-root'
    with archive.session(db):
        with archive.identity(ticker='OUTER', cik='123'):
            with pytest.raises(ValueError):
                with archive.session(db, root=alternate_root):
                    assert Context().run(archive.is_active) is False
                    archive.record('synthetic', 'inner', {}, 1)
                    raise ValueError('synthetic unwind')
            archive.record('synthetic', 'outer', {}, 2)
    events = rows(db, 'source_records')
    assert events[0]['ticker'] is None and events[1]['ticker'] == 'OUTER'
    assert (alternate_root / events[0]['path']).exists()
    assert (env['data'] / events[1]['path']).exists()
    assert not archive.is_active()


def test_fsync_of_temporary_file_failure_cleans_only_own_temporary(db, env, monkeypatch):
    import hashlib
    import stat
    from shared import source_archive as archive
    digest = hashlib.sha256(b'1').hexdigest()
    bucket = env['data'] / 'source_archive' / digest[:2]
    bucket.mkdir(parents=True)
    other = bucket / '.tmp-other-writer'
    other.write_bytes(b'other writer')
    real_fsync = archive.os.fsync
    calls = []
    def fail_file(fd):
        calls.append(fd)
        if stat.S_ISREG(archive.os.fstat(fd).st_mode):
            raise OSError('synthetic file fsync failure')
        real_fsync(fd)
    monkeypatch.setattr(archive.os, 'fsync', fail_file)
    with archive.session(db):
        with pytest.raises(archive.ArchiveError):
            archive.record('synthetic', 'facts', {}, 1)
    assert calls
    assert list(bucket.iterdir()) == [other]
    assert other.read_bytes() == b'other writer'
    assert [e['status'] for e in rows(db, 'source_records')] == ['error']


def test_cyclic_request_is_archive_error_without_files(db, env):
    from shared import source_archive as archive
    request = {}
    request['recursive'] = request
    with archive.session(db):
        with pytest.raises(archive.ArchiveError):
            archive.record('synthetic', 'facts', request, 1)
    assert list((env['data'] / 'source_archive').rglob('*.gz')) == []


def test_invalid_session_root_is_archive_error_and_context_stays_inactive(db):
    from shared import source_archive as archive
    with pytest.raises(archive.ArchiveError):
        with archive.session(db, root=object()):
            pass
    assert not archive.is_active()
