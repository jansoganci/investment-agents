"""Small source-provenance adapters; no fetching, formulas, UI or cache policy."""
import re
import math
from dataclasses import asdict
from functools import wraps

from shared import source_archive


def used(records, *, role=None):
    """Call only where received records are actually consumed, not on fetch."""
    for record_id in dict.fromkeys(records):
        source_archive.use(record_id, role=role)


def sec_result(url, body=None, error=None):
    kind = ('companyfacts' if '/companyfacts/' in url else
            'submissions' if '/submissions/' in url else
            'filing' if '/Archives/edgar/data/' in url else 'lookup')
    match = re.search(r'CIK(\d+)', url) or re.search(r'/edgar/data/(\d+)/', url)
    cik = str(int(match[1])).zfill(10) if match else None
    return source_archive.record('sec', kind, {'url': url}, body,
                                 representation='http_body_decoded', cik=cik,
                                 status='error' if error is not None else 'ok', error=error)


def sec_decode_error(url, error):
    # The HTTP body was already fetched/archived. Parsing is not another fetch.
    source_archive.record('sec', 'decode_error', {'url': url}, None,
                          origin='derived', status='error', error=error)


def library_json(value):
    """Serialize only already-received library values; missing is never zero."""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): library_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [library_json(v) for v in value]
    if hasattr(value, 'isoformat'):
        return value.isoformat()
    if hasattr(value, 'item'):
        return library_json(value.item())
    raise source_archive.ArchiveError('unsupported received library value')


def yahoo_chart(symbol, period, interval, frame, result):
    if not source_archive.is_active():
        return
    history = library_json(frame.to_dict(orient='split'))
    history['index_timezone'] = str(getattr(frame.index, 'tz', '') or '')
    day = frame.index[-1].date().isoformat() if len(frame.index) else None
    source_archive.record('yahoo', 'chart', {'method': 'yfinance.history', 'symbol': symbol,
                          'period': period, 'interval': interval, 'auto_adjust': False, 'actions': True},
                          {'library_history': history, 'application_chart': result,
                           'description': 'Parsed library history and application chart; not an HTTP response'},
                          ticker=symbol, trading_date=day)


def yahoo_quote(symbol, received, result):
    if source_archive.is_active():
        source_archive.record('yahoo', 'quote', {'method': 'yfinance.fast_info', 'symbol': symbol},
                              {'accessed_fields': library_json(received), 'application_quote': result,
                               'description': 'Only library fields already accessed; provider date unavailable'},
                              ticker=symbol)


def yahoo_error(symbol, kind, error):
    source_archive.record('yahoo', kind, {'method': 'yfinance.' + kind, 'symbol': symbol},
                          None, ticker=symbol, status='error', error=error)


def analysis_identity(fn):
    @wraps(fn)
    def wrapped(conn, ticker, *args, **kwargs):
        if not source_archive.is_active():
            return fn(conn, ticker, *args, **kwargs)
        row = conn.execute('SELECT id,cik FROM stocks WHERE upper(ticker)=? ORDER BY id LIMIT 1',
                           (ticker.upper(),)).fetchone()
        with source_archive.identity(ticker=ticker.upper(), stock_id=row[0] if row else None,
                                     cik=row[1] if row else None):
            return fn(conn, ticker, *args, **kwargs)
    return wrapped


def provided_sec(ticker, cik, facts, submissions):
    """Injected/saved sources are input, not evidence of a fresh HTTP request."""
    if source_archive.is_active():
        for kind, payload in (('companyfacts', facts), ('submissions', submissions)):
            if payload is None:
                continue
            source_archive.record('sec', kind, {'method': 'provided analysis input'}, payload,
                                  ticker=ticker, cik=cik, origin='provided')


def valuation_shares(ticker, count, day):
    source_archive.record('sec', 'outstanding_shares_used', {'method': 'valuation.market_value'},
                          {'value': count, 'as_of': day, 'kind': 'outstanding shares or ADS; not weighted diluted shares'},
                          ticker=ticker, source_date=day, origin='derived')


def valuation_inputs(conn, ticker, facts, market):
    if not source_archive.is_active():
        return
    from shared import prices
    symbols = list(dict.fromkeys(s for s in (ticker, prices.fx_symbol(facts.currency), prices.TEN_YEAR) if s))
    marks = ','.join('?' for _ in symbols)
    tables = {}
    for table, extra in (('prices_effective', ''), ('price_corrections', " AND status='applied'")):
        cur = conn.execute(f'SELECT * FROM {table} WHERE symbol IN ({marks}){extra} ORDER BY id', symbols)
        columns = [d[0] for d in cur.description]
        tables[table] = [dict(zip(columns, row)) for row in cur.fetchall()]
    cik = str(facts.cik).zfill(10) if facts.cik else None
    source_archive.record('sqlite', 'prices_effective', {'symbols': symbols, 'tables': list(tables)}, tables,
                          origin='database', ticker=ticker, cik=cik, trading_date=market.as_of)
    source_archive.record('analysis', 'valuation_inputs', {'method': 'existing Market inputs'},
                          {'market': library_json(asdict(market)), 'currency': facts.currency},
                          origin='derived', ticker=ticker, cik=cik,
                          period_end=facts.ttm_end or (facts.annual_ends[-1] if facts.annual_ends else None),
                          trading_date=market.as_of)
