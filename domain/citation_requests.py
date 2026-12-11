"""根据文献语境查词义后核对双语裁定，给编辑已核证译名和报告出处。"""
import json
import math
from runtime.errors import BusinessError
from runtime.records import active, expect, pick, read, require, rows, terms


FIELDS = ('context', 'term', 'source_locale', 'target_locale', 'decision', 'decision_seen', 'publication')
TABLE = 'citation_requests'


def values_for(conn, body):
    values = {
        'context': read(body, 'context', 'code'),
        'term': read(body, 'term', 'text'),
        'source_locale': read(body, 'source_locale', 'choice:zh:en:fr'),
        'target_locale': read(body, 'target_locale', 'choice:zh:en:fr'),
        'decision': read(body, 'decision', 'code'),
        'decision_seen': read(body, 'decision_seen', 'int:1:1000000'),
        'publication': read(body, 'publication', 'text'),
    }
    require(conn, 'survey_contexts', values['context'], live=True)
    require(conn, 'translation_decisions', values['decision'], live=True)

    return values


def current(conn, body, role):
    """Return the current record, including explicit withdrawal state."""
    return require(conn, TABLE, read(body, 'code', 'code'))


def revisions(conn, body, role):
    item = current(conn, body, role)
    records = rows(conn, """SELECT revision, actor_role, action, recorded_at, snapshot
        FROM citation_requests_revisions WHERE code=? ORDER BY revision DESC""", (item['code'],))
    for row in records:
        row['snapshot'] = json.loads(row['snapshot'])
    return {'code': item['code'], 'revisions': records}


def remember(conn, code, role, action):
    item = require(conn, TABLE, code)
    snapshot = json.dumps(item, ensure_ascii=False, sort_keys=True)
    conn.execute(
        "INSERT INTO citation_requests_revisions(code, revision, actor_role, action, snapshot) VALUES (?,?,?,?,?)",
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
        'INSERT INTO citation_requests(code, context, term, source_locale, target_locale, decision, decision_seen, publication) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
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
        'UPDATE citation_requests SET context=?, term=?, source_locale=?, target_locale=?, decision=?, decision_seen=?, publication=?, revision=revision+1 WHERE code=?',
        (*(values[name] for name in FIELDS), previous['code']),
    )
    return remember(conn, previous['code'], role, 'revised')


def withdraw(conn, body, role):
    expect(body, ('code', 'if_revision'))
    previous = checked_revision(conn, body)
    conn.execute(
        'UPDATE citation_requests SET withdrawn=1, revision=revision+1 WHERE code=?',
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
    matches = rows(conn, f'SELECT * FROM citation_requests WHERE {where_sql} ORDER BY code LIMIT ?', (*values, limit + 1))
    return {'items': matches[:limit], 'next': matches[limit-1]['code'] if len(matches) > limit else None}


def values_for_filter(column, body):
    policies = {'context': 'code', 'term': 'text', 'source_locale': 'choice:zh:en:fr', 'target_locale': 'choice:zh:en:fr', 'decision': 'code', 'decision_seen': 'int:1:1000000', 'publication': 'text'}
    return read(body, column, policies[column])


def evaluate(conn, body, role):
    from domain import translation_decisions,term_senses
    citation = require(conn,TABLE,read(body,'code','code'),live=True)
    request = {'context':citation['context'],'query':citation['term'],'locale':citation['source_locale']}
    matches = term_senses.evaluate(conn,request,role)
    decision = require(conn,'translation_decisions',citation['decision'])
    review = translation_decisions.evaluate(conn,{'code':decision['code']},role)
    matched = bool(matches['matches']) and matches['matches'][0]['sense']==decision['origin']
    if not matched or review['status']!='equivalent' or review['decision_revision']!=citation['decision_seen'] or review['target_locale']!=citation['target_locale'] or review['source_locale']!=citation['source_locale']:
        return {'status':'refer_editor','rendering':None}
    return {'status':'ready_to_cite','rendering':review['rendering'],'source':review['witness'],
            'publication':citation['publication'],'citation_revision':citation['revision']}
