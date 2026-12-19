"""Provider integration uses fake transport/local fixtures, never external requests."""
import json
import pytest

from shared import runlog, sec


class Reply:
    headers = {}
    def __init__(self, body):
        self.body = body
    def __enter__(self):
        return self
    def __exit__(self, *_):
        return False
    def read(self):
        return self.body


def test_logged_sec_fetch_keeps_original_body_without_an_extra_request(db, monkeypatch):
    from shared import source_archive
    raw = b'{ "cik":21344, "facts":{}, "entityName":"Example" }'
    requests = []
    def respond(request, timeout):
        requests.append(request.full_url)
        return Reply(raw)
    monkeypatch.setattr(sec, 'user_agent', lambda: 'archive-tests test@example.invalid')
    monkeypatch.setattr(sec.urllib.request, 'urlopen', respond)
    monkeypatch.setattr(sec.time, 'sleep', lambda _: None)
    with runlog.run('analysis') as job:
        assert sec.company_facts('21344') == json.loads(raw)
        row = db.execute("SELECT id, run_id FROM source_records WHERE source='sec' AND kind='companyfacts'").fetchone()
        assert row and row[1] == job.id
        assert source_archive.read(row[0]) == raw
    assert len(requests) == 1
    assert db.execute('SELECT status FROM runs WHERE id=?', (job.id,)).fetchone() == ('ok',)


def test_yahoo_archives_received_library_data_and_only_accessed_quote_fields(db, monkeypatch):
    import types
    from shared import source_archive
    from shared.prices import yahoo
    from tests.test_prices import _Ticker, _frame
    ticker = _Ticker('KO', _frame())
    calls = []
    original = ticker.history
    def history(**kwargs):
        calls.append(kwargs)
        return original(**kwargs)
    ticker.history = history
    monkeypatch.setattr(yahoo, '_yf', lambda: types.SimpleNamespace(Ticker=lambda _: ticker))
    monkeypatch.setattr(yahoo, 'SPACING', 0)
    with runlog.run('prices') as job:
        raw = yahoo.chart('KO')
        quote = yahoo.quotes(['KO'])
        row = db.execute("SELECT id,representation FROM source_records WHERE kind='chart'").fetchone()
        assert row and row[1] == 'application_json'
        saved = source_archive.read(row[0])
        assert saved['application_chart'] == raw
        assert saved['library_history']['columns'] == list(ticker.frame.columns)
        assert saved['library_history']['data'][1][0] is None  # NaN stays missing
        qid = db.execute("SELECT id FROM source_records WHERE kind='quote'").fetchone()[0]
        saved_quote = source_archive.read(qid)
        assert saved_quote['accessed_fields']['market_cap'] == ticker.fast_info['market_cap']
        assert saved_quote['application_quote'] == quote['KO']
    assert len(calls) == 1


def test_analysis_links_database_inputs_and_replays_kpis_offline(db):
    from agents.analysis import card, run
    from agents.analysis.measures import Market, analyse
    from agents.analysis.comparison import comparison
    from shared import source_archive
    from shared.sec.facts import Facts
    from tests.fixtures.loader import FixtureSources
    with runlog.run('analysis') as job:
        out = run.analyze(db, 'KO', FixtureSources(), use_ai=False, run=job)
        saved = card.last_fundamental(__import__('pathlib').Path(out.card_path).read_text())[1]
    records = {kind: rid for rid, kind in db.execute('SELECT id,kind FROM source_records WHERE run_id=?', (job.id,))}
    assert {'companyfacts', 'submissions', 'prices_effective', 'valuation_inputs'} <= records.keys()
    assert db.execute("SELECT count(*) FROM source_records WHERE run_id=? AND origin='database' AND fetched_at IS NOT NULL", (job.id,)).fetchone()[0] == 0
    with runlog.run('replay') as replay:
        raw = source_archive.read(records['companyfacts'])
        subs = source_archive.read(records['submissions'])
        context = source_archive.read(records['valuation_inputs'])
        facts = Facts(raw, subs)
        market = Market(**context['market'])
        again = analyse(facts, 'KO', market)
        assert comparison(facts, market) == saved['comparison']
        assert (again.grade, again.lynch_type) == (saved['grade'], saved['lynch_type'])
        assert db.execute("SELECT count(*) FROM source_uses WHERE run_id=? AND origin='archive'", (replay.id,)).fetchone()[0] == 3
        assert db.execute('SELECT count(*) FROM source_records WHERE run_id=?', (replay.id,)).fetchone()[0] == 0


def test_archive_metadata_and_payload_never_enter_company_export(db):
    import sqlite3
    import pytest
    from shared import source_archive
    from shared.export import cards, run
    from tests.export.test_cards import setup
    from tests.export.test_export import SUNDAY_NOON
    setup(db)
    def build():
        conn = run.connect()
        try:
            with pytest.raises(sqlite3.DatabaseError):
                conn.execute('SELECT * FROM source_records').fetchall()
            return cards.build(conn, '2026-W49', final=False, now=SUNDAY_NOON)
        finally:
            conn.close()
    before = build()
    with runlog.run('archive-test'):
        source_archive.record('sec', 'filing', {'url': 'https://example.invalid/filing'},
                              {'private_note': 'LOCAL_ARCHIVE_CANARY', 'token': 'SYNTHETIC_SECRET'})
    assert build() == before
    assert 'LOCAL_ARCHIVE_CANARY' not in json.dumps(build())


def test_invalid_sec_json_records_failure_without_a_second_fetch(db, monkeypatch):
    import pytest
    monkeypatch.setattr(sec, 'user_agent', lambda: 'tests contact@example.invalid')
    calls = []
    def respond(req, timeout):
        calls.append(req.full_url)
        return Reply(b'<html>not JSON</html>')
    monkeypatch.setattr(sec.urllib.request, 'urlopen', respond)
    with pytest.raises(sec.SecError):
        with runlog.run('analysis'):
            sec.company_facts(21344)
    assert len(calls) == 1
    assert db.execute("SELECT count(*) FROM source_records WHERE status='error'").fetchone()[0] == 1
    assert db.execute("SELECT count(*) FROM source_records WHERE fetched_at IS NOT NULL").fetchone()[0] == 1
    assert db.execute('SELECT status FROM runs').fetchone() == ('error',)


def test_empty_yahoo_result_is_recorded_as_error(db, monkeypatch):
    import types
    import pytest
    from shared.prices import yahoo
    from tests.test_prices import _Ticker
    ticker = _Ticker('EMPTY', None)
    monkeypatch.setattr(yahoo, '_yf', lambda: types.SimpleNamespace(Ticker=lambda _: ticker))
    monkeypatch.setattr(yahoo, 'SPACING', 0)
    with pytest.raises(yahoo.YahooError):
        with runlog.run('prices'):
            yahoo.chart('EMPTY')
    assert db.execute("SELECT status FROM source_records WHERE kind='chart'").fetchone() == ('error',)


def test_missing_quote_field_is_recorded_without_changing_fallback(db, monkeypatch):
    import types
    from shared.prices import yahoo
    monkeypatch.setattr(yahoo, '_yf', lambda: types.SimpleNamespace(Ticker=lambda _: types.SimpleNamespace(fast_info={})))
    monkeypatch.setattr(yahoo, 'SPACING', 0)
    with runlog.run('prices'):
        assert yahoo.quotes(['EMPTY']) == {}
    assert db.execute("SELECT status FROM source_records WHERE kind='quote'").fetchall() == [('error',)]


def test_yahoo_retry_preserves_each_failed_attempt_without_extra_calls(db, monkeypatch):
    import types
    from shared.prices import yahoo
    from tests.test_prices import _Ticker, _frame
    ticker = _Ticker('KO', _frame())
    original = ticker.history
    calls = []
    def history(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise RuntimeError('429 synthetic rate limit')
        return original(**kwargs)
    ticker.history = history
    monkeypatch.setattr(yahoo, '_yf', lambda: types.SimpleNamespace(Ticker=lambda _: ticker))
    monkeypatch.setattr(yahoo, 'SPACING', 0)
    monkeypatch.setattr(yahoo.time, 'sleep', lambda _: None)
    with runlog.run('prices'):
        assert yahoo.chart('KO')['meta']['symbol'] == 'KO'
    assert len(calls) == 2
    assert db.execute("SELECT status FROM source_records WHERE kind='chart' ORDER BY id").fetchall() == [('error',), ('ok',)]


@pytest.mark.parametrize('operation,kind', [('chart', 'chart_metadata'), ('quote', 'quote')])
def test_lazy_yahoo_field_errors_are_recorded_and_still_propagate(db, monkeypatch, operation, kind):
    import types
    from shared.prices import yahoo
    from tests.test_prices import _Ticker, _frame
    class BrokenInfo:
        def __getitem__(self, key):
            raise RuntimeError('synthetic library failure')
    ticker = _Ticker('KO', _frame())
    ticker.fast_info = BrokenInfo()
    monkeypatch.setattr(yahoo, '_yf', lambda: types.SimpleNamespace(Ticker=lambda _: ticker))
    monkeypatch.setattr(yahoo, 'SPACING', 0)
    with pytest.raises(RuntimeError, match='synthetic library failure'):
        with runlog.run('prices'):
            yahoo.chart('KO') if operation == 'chart' else yahoo.quotes(['KO'])
    assert db.execute('SELECT status FROM source_records WHERE kind=?', (kind,)).fetchall() == [('error',)]
    if operation == 'chart':
        assert db.execute("SELECT status FROM source_records WHERE kind='chart'").fetchall() == [('ok',)]
