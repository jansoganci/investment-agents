"""Opt-in local source provenance; importing this module performs no I/O.

``root`` is DATA_DIR, not its source_archive child. Objects use canonical UTF-8
JSON (or the supplied decoded HTTP bytes), SHA-256 and deterministic gzip.
Metadata is committed per event/use on the caller's idle metadata connection.
Files are installed before metadata: a crash/DB failure can leave a complete,
unreferenced object, but never a successful event pointing to a partial write.
This is a local POSIX store, not a network cache or replay policy.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
import gzip
import hashlib
import json
import os
import re
import sqlite3
import stat
import subprocess
import uuid
from urllib.parse import urlsplit, urlunsplit


def _safe_request(value):
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            normalized = re.sub('[^a-z0-9]', '', str(key).lower())
            secret = normalized == 'key' or any(part in normalized for part in
                         ('secret', 'token', 'password', 'passwd', 'auth', 'apikey',
                          'accesskey', 'privatekey', 'cookie', 'credential', 'signature', 'sessionid'))
            result[str(key)] = '[REDACTED]' if secret else _safe_request(item)
        return result
    if isinstance(value, (tuple, list)):
        return [_safe_request(item) for item in value]
    if isinstance(value, str):
        def clean(match):
            try:
                url = urlsplit(match.group())
                host = url.netloc.rsplit('@', 1)[-1]
                return urlunsplit((url.scheme, host, url.path, '', ''))
            except ValueError:
                return '[INVALID_URL]'
        return re.sub(r'(?i)(?:[a-z][a-z0-9+.-]*:)?//[^\s<>"\']+', clean, value)
    return value


def _safe_error(error):
    if error is None:
        return None
    if isinstance(error, BaseException):
        value = {'type': type(error).__name__}
        code = getattr(error, 'code', None)
    elif isinstance(error, dict):
        value = {}
        name = error.get('type')
        if isinstance(name, str) and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.]{0,79}', name):
            value['type'] = name
        code = error.get('code')
    else:
        return {'type': 'UnspecifiedError'}
    if isinstance(code, int) and not isinstance(code, bool):
        value['code'] = code
    elif isinstance(code, str) and re.fullmatch(r'[A-Z_][A-Z0-9_]{0,39}', code):
        value['code'] = code
    return value


def _json(value):
    def validate(item):
        if isinstance(item, dict):
            for key, child in item.items():
                if not isinstance(key, str):
                    raise TypeError
                validate(child)
        elif isinstance(item, list):
            for child in item:
                validate(child)
        elif item is not None and not isinstance(item, (str, int, float, bool)):
            raise TypeError
    try:
        validate(value)
        return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    except Exception:
        raise ArchiveError('archive JSON encoding failed') from None


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds').replace('+00:00', 'Z')


def _relative(digest):
    if not isinstance(digest, str) or not re.fullmatch('[0-9a-f]{64}', digest):
        raise ArchiveError('invalid archive digest')
    return f'source_archive/{digest[:2]}/{digest}.gz'


@contextmanager
def _object_dir(root, digest, *, create=False):
    """Walk beneath the selected root without following symlinks, including races."""
    parts = _relative(digest).split('/')
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in parts[:-1]:
            if create:
                try:
                    os.mkdir(part, mode=0o700, dir_fd=fd)
                    os.fsync(fd)
                except FileExistsError:
                    pass
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd, parts[-1]
    finally:
        os.close(fd)


def _verified(directory, name, digest, size):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    with os.fdopen(fd, 'rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ArchiveError('archive object is not a regular file')
        compressed = stream.read()
        if not compressed.startswith(b'\x1f\x8b'):
            raise ArchiveError('archive object is not gzip')
        raw = gzip.decompress(compressed)
    if hashlib.sha256(raw).hexdigest() != digest or len(raw) != size:
        raise ArchiveError('archive integrity check failed')
    return raw


def _install(root, digest, raw):
    """Durable complete object first, atomic no-clobber hard-link second."""
    root.mkdir(parents=True, exist_ok=True)
    with _object_dir(root, digest, create=True) as (directory, name):
        try:
            _verified(directory, name, digest, len(raw))
            return
        except FileNotFoundError:
            pass
        compressed = gzip.compress(raw, mtime=0)
        temporary = '.tmp-' + uuid.uuid4().hex
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=directory)
        try:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(compressed)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.link(temporary, name, src_dir_fd=directory, dst_dir_fd=directory,
                        follow_symlinks=False)
            except FileExistsError:
                _verified(directory, name, digest, len(raw))
            os.fsync(directory)
        finally:
            os.unlink(temporary, dir_fd=directory)


@lru_cache(maxsize=1)
def _checkout_sha():
    return _git('rev-parse', 'HEAD')


def _git(*args):
    try:
        return subprocess.run(['git', *args], cwd=Path(__file__).resolve().parents[1],
                              check=True, capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


@dataclass(frozen=True)
class _Session:
    conn: sqlite3.Connection
    run_id: object
    root: Path
    code_sha: object
    code_dirty: object


@contextmanager
def session(conn, run_id=None, *, root=None, code_sha=None):
    """Activate recording on an idle, caller-owned SQLite metadata connection.

    Does not migrate, close, or commit unrelated work. HEAD is cached locally;
    code_dirty is observed at session entry (NULL if git is unavailable).
    Nested scopes restore their predecessor, including identity defaults.
    """
    from shared import config
    _idle(conn)
    dirty = _git('status', '--porcelain', '--untracked-files=normal')
    try:
        state = _Session(conn, run_id, Path(root if root is not None else config.data_dir()).resolve(),
                         code_sha if code_sha is not None else _checkout_sha(),
                         None if dirty is None else int(bool(dirty)))
    except Exception:
        raise ArchiveError('invalid archive session configuration') from None
    token = _active.set(state)
    company_token = _company.set(None)
    capture_token = _captures.set(())
    try:
        yield state
    finally:
        _captures.reset(capture_token)
        _company.reset(company_token)
        _active.reset(token)


def _insert(state, values):
    columns = ','.join(values)
    placeholders = ','.join('?' for _ in values)
    with _transaction(state.conn):
        cur = state.conn.execute(f'INSERT INTO source_records ({columns}) VALUES ({placeholders})',
                                 tuple(values.values()))
        record_id = cur.lastrowid
    return record_id


def _idle(conn):
    try:
        active = conn.in_transaction
    except sqlite3.Error:
        raise ArchiveError('archive metadata connection unavailable') from None
    if active:
        raise ArchiveError('archive refuses an unowned active transaction')


@contextmanager
def _transaction(conn):
    _idle(conn)
    try:
        conn.execute('BEGIN IMMEDIATE')
    except sqlite3.Error:
        raise ArchiveError('archive metadata transaction unavailable') from None
    try:
        yield
        conn.commit()
    except BaseException as exc:
        conn.rollback()
        if isinstance(exc, Exception):
            raise ArchiveError('archive metadata write failed') from None
        raise


def _use(state, record_id, kind, origin):
    state.conn.execute('INSERT INTO source_uses(record_id,run_id,used_at,role,origin) VALUES (?,?,?,?,?)',
                       (record_id, state.run_id, _now(), kind, origin))


class ArchiveError(RuntimeError):
    """Archive persistence or integrity failed (messages never contain source secrets)."""


_active: ContextVar[_Session | None] = ContextVar('source_archive_session', default=None)
_company: ContextVar[tuple | None] = ContextVar('source_archive_identity', default=None)
_captures: ContextVar[tuple] = ContextVar('source_archive_captures', default=())


@contextmanager
def capture():
    """Collect newly observed successful record IDs, without asserting use."""
    records = []
    token = _captures.set((*_captures.get(), records))
    try:
        yield records
    finally:
        _captures.reset(token)


def use(record_id, *, role=None, origin=None):
    """Explicit consumption boundary, not fetch/inspection. Requires a run."""
    state = _active.get()
    if state is None:
        return
    _idle(state.conn)
    row = state.conn.execute('SELECT status,kind,origin FROM source_records WHERE id=?', (record_id,)).fetchone()
    if (state.run_id is None or row is None or row[0] != 'ok'
            or origin not in (None, row[2], 'archive') or (role is not None and (not isinstance(role, str) or not role))):
        raise ArchiveError('invalid archive source use')
    with _transaction(state.conn):
        _use(state, record_id, role or row[1], origin or row[2])


def is_active() -> bool:
    """Cheap opt-in check; does not touch storage or configuration."""
    return _active.get() is not None


@contextmanager
def identity(ticker=None, cik=None, stock_id=None):
    """Replace *all* defaults, clearing omitted fields; inactive sessions no-op.

    For example identity(ticker='USDTRY=X') clears the enclosing stock/CIK.
    record(ticker=...) also suppresses inheritance when that ticker differs.
    """
    if _active.get() is None:
        yield
        return
    token = _company.set((ticker, cik, stock_id))
    try:
        yield
    finally:
        _company.reset(token)


def record(source, kind, request, payload, *, origin='fetched',
           representation='application_json', ticker=None, cik=None, stock_id=None,
           source_date=None, period_end=None, trading_date=None, status='ok', error=None):
    """Append an observation only; use() records consumption separately.

    http_body_decoded requires bytes; application_json requires JSON types.
    Provider dates are supplied by the caller and are never inferred. Error
    events require payload=None and retain only an error type/code. Requests
    are redacted, not payloads: never supply credentials as source content.
    """
    state = _active.get()
    if state is None:
        return None
    _idle(state.conn)
    if (origin not in ('fetched', 'database', 'cache', 'archive', 'derived', 'provided')
            or representation not in ('application_json', 'http_body_decoded')
            or status not in ('ok', 'error')
            or (status == 'error' and payload is not None)
            or (status == 'ok' and representation == 'http_body_decoded' and not isinstance(payload, bytes))):
        raise ArchiveError('invalid archive record arguments')
    defaults = _company.get()
    # A different instrument must never inherit the analysis company's identity.
    if defaults is not None and (ticker is None or ticker == defaults[0]):
        ticker = ticker if ticker is not None else defaults[0]
        cik = cik if cik is not None else defaults[1]
        stock_id = stock_id if stock_id is not None else defaults[2]
    try:
        safe_request = _json(_safe_request(request))
    except Exception:
        raise ArchiveError('invalid archive request metadata') from None
    now = _now()
    values = dict(run_id=state.run_id, stock_id=stock_id, ticker=ticker, cik=cik,
                  source=source, kind=kind, request=safe_request, origin=origin,
                  representation=representation, source_date=source_date,
                  period_end=period_end, trading_date=trading_date,
                  fetched_at=now if origin == 'fetched' else None, created_at=now,
                  sha256=None, path=None, size_bytes=None, status=status,
                  error=_json(_safe_error(error)) if error is not None else None,
                  code_sha=state.code_sha, code_dirty=state.code_dirty)
    if status == 'ok':
        try:
            raw = payload if representation == 'http_body_decoded' else _json(payload).encode('utf-8')
            digest = hashlib.sha256(raw).hexdigest()
            _install(state.root, digest, raw)
        except Exception as exc:
            values.update(status='error', error=_json(_safe_error(exc)))
            try:
                _insert(state, values)
            except ArchiveError:
                pass  # best effort: the metadata disk/connection may have failed too
            raise ArchiveError('archive object write failed') from None
        values.update(sha256=digest, path=_relative(digest), size_bytes=len(raw))
    record_id = _insert(state, values)
    if status == 'ok':
        for captured in _captures.get():
            captured.append(record_id)
    return record_id


def read(record_id, *, conn=None):
    """Verify/decode a payload only; use(..., origin='archive') marks replay use.

    Outside sessions the default metadata connection is read-only and the root
    is config.data_dir(). For a custom root, read within session(root=...).
    An explicit conn inside a session must be that session's connection.
    """
    from shared import config, db
    state = _active.get()
    if state is not None:
        _idle(state.conn)
        if conn is not None and conn is not state.conn:
            raise ArchiveError('archive reuse requires the active metadata connection')
    owned = conn is None and state is None
    try:
        conn = conn if conn is not None else state.conn if state is not None else db.connect_readonly()
        cursor = conn.execute('SELECT * FROM source_records WHERE id=?', (record_id,))
        result = cursor.fetchone()
        if result is None:
            raise ArchiveError('unknown source record')
        item = dict(zip([col[0] for col in cursor.description], result))
        root = state.root if state is not None else config.data_dir()
        if (item['status'] != 'ok' or item['path'] != _relative(item['sha256'])
                or item['representation'] not in ('application_json', 'http_body_decoded')):
            raise ArchiveError('invalid source record')
        with _object_dir(root, item['sha256']) as (directory, name):
            raw = _verified(directory, name, item['sha256'], item['size_bytes'])
        value = raw if item['representation'] == 'http_body_decoded' else json.loads(raw)
        if item['representation'] == 'application_json':
            _json(value)  # reject non-JSON constants accepted by Python's permissive decoder
        return value
    except Exception:
        raise ArchiveError('archive read failed') from None
    finally:
        if owned and conn is not None:
            conn.close()
