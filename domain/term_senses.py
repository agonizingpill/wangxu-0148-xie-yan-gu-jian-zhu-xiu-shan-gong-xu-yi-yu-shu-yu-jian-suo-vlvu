"""语境优先筛词义，再用重音折叠和词元覆盖查同语、跨语候选。"""
import json
import math
from runtime.errors import BusinessError
from runtime.records import active, expect, pick, read, require, rows, terms


FIELDS = ('locale', 'phrase', 'source_line', 'lexical_note', 'canonical', 'domain_weight', 'source_seen')
TABLE = 'term_senses'


def values_for(conn, body):
    values = {
        'locale': read(body, 'locale', 'choice:zh:en:fr'),
        'phrase': read(body, 'phrase', 'text'),
        'source_line': read(body, 'source_line', 'code'),
        'lexical_note': read(body, 'lexical_note', 'text'),
        'canonical': read(body, 'canonical', 'code'),
        'domain_weight': read(body, 'domain_weight', 'real:0:1'),
        'source_seen': read(body, 'source_seen', 'int:1:1000000'),
    }
    require(conn, 'source_lines', values['source_line'], live=True)

    return values


def current(conn, body, role):
    """Return the current record, including explicit withdrawal state."""
    return require(conn, TABLE, read(body, 'code', 'code'))


def revisions(conn, body, role):
    item = current(conn, body, role)
    records = rows(conn, """SELECT revision, actor_role, action, recorded_at, snapshot
        FROM term_senses_revisions WHERE code=? ORDER BY revision DESC""", (item['code'],))
    for row in records:
        row['snapshot'] = json.loads(row['snapshot'])
    return {'code': item['code'], 'revisions': records}


def remember(conn, code, role, action):
    item = require(conn, TABLE, code)
    snapshot = json.dumps(item, ensure_ascii=False, sort_keys=True)
    conn.execute(
        "INSERT INTO term_senses_revisions(code, revision, actor_role, action, snapshot) VALUES (?,?,?,?,?)",
        (code, item['revision'], role, action, snapshot),
    )
    return item


def register(conn, body, role):
    code = read(body, 'code', 'code')
    expect(body, ('code', *FIELDS))
    if pick(conn, TABLE, code):
        raise BusinessError('Existing code has its own revision history', code='duplicate_code')
    values = values_for(conn, body)
    conn.execute(
        'INSERT INTO term_senses(code, locale, phrase, source_line, lexical_note, canonical, domain_weight, source_seen) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
        (code, *(values[name] for name in FIELDS)),
    )
    return remember(conn, code, role, 'registered')


def checked_revision(conn, body):
    code = read(body, 'code', 'code')
    previous = require(conn, TABLE, code, live=True)
    expected = read(body, 'if_revision', 'int:1:1000000000')
    if expected != previous['revision']:
        raise BusinessError('Revision moved, refresh before changing this record', code='stale_revision')
    return previous


def revise(conn, body, role):
    expect(body, ('code', 'if_revision', *FIELDS))
    previous = checked_revision(conn, body)
    values = values_for(conn, {**previous, **body})
    if all(previous[name] == values[name] for name in FIELDS):
        return previous
    conn.execute(
        'UPDATE term_senses SET locale=?, phrase=?, source_line=?, lexical_note=?, canonical=?, domain_weight=?, source_seen=?, revision=revision+1 WHERE code=?',
        (*(values[name] for name in FIELDS), previous['code']),
    )
    return remember(conn, previous['code'], role, 'revised')


def withdraw(conn, body, role):
    expect(body, ('code', 'if_revision'))
    previous = checked_revision(conn, body)
    conn.execute(
        'UPDATE term_senses SET withdrawn=1, revision=revision+1 WHERE code=?',
        (previous['code'],),
    )
    return remember(conn, previous['code'], role, 'withdrawn')


def browse(conn, body, role):
    limit = read(body, 'limit', 'int:1:100', default=30)
    cursor = read(body, 'after', 'code', default=None)
    where = ['withdrawn=0']
    values = []
    if cursor is not None:
        where.append('code > ?')
        values.append(cursor)
    for column in FIELDS:
        if column in body:
            where.append(column + '=?')
            values.append(values_for_filter(column, body))
    expect(body, ('limit', 'after', *FIELDS))
    where_sql = ' AND '.join(where)
    matches = rows(conn, f'SELECT * FROM term_senses WHERE {where_sql} ORDER BY code LIMIT ?', (*values, limit + 1))
    return {'items': matches[:limit], 'next': matches[limit-1]['code'] if len(matches) > limit else None}


def values_for_filter(column, body):
    policies = {'locale': 'choice:zh:en:fr', 'phrase': 'text', 'source_line': 'code', 'lexical_note': 'text', 'canonical': 'code', 'domain_weight': 'real:0:1', 'source_seen': 'int:1:1000000'}
    return read(body, column, policies[column])


def evaluate(conn, body, role):
    from domain.source_lines import evaluate as verified
    query = terms(read(body,'query'))
    locale = read(body,'locale','choice:zh:en:fr')
    context = require(conn,'survey_contexts',read(body,'context','code'))
    if context['withdrawn']:
        return {'status':'archive_context','matches':[]}
    if not query:
        return {'status':'empty_query','matches':[]}
    result = []
    for s in active(conn,TABLE):
        source = require(conn,'source_lines',s['source_line'])
        other = require(conn,'survey_contexts',source['context'])
        if (context['part'],context['phase'])!=(other['part'],other['phase']):
            continue
        proof = verified(conn,{'code':source['code']},role)
        if not proof['eligible'] or proof['line_revision']!=s['source_seen']:
            continue
        tokens = terms(s['phrase'])
        overlap = len(query & tokens)
        if not overlap:
            continue
        score = 2*overlap/max(len(query),len(tokens)) + s['domain_weight'] + (0.25 if locale==s['locale'] else 0)
        result.append({'sense':s['code'],'score':round(score,6),'canonical':s['canonical'],
                       'sense_revision':s['revision'],'source_revision':proof['line_revision'],'part':other['part'],'phase':other['phase']})
    result.sort(key=lambda row:(-row['score'],row['sense']))
    return {'status':'matches' if result else 'no_documented_sense','matches':result}
