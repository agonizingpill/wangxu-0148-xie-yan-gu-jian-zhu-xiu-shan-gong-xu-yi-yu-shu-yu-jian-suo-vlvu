"""只有在当前语境和已核读状态的原文行才能支持译名。"""
import json
import math
from runtime.errors import BusinessError
from runtime.records import active, expect, pick, read, require, rows, terms


FIELDS = ('context', 'locale', 'transcription', 'paragraph', 'source_ref', 'confirmed', 'certainty', 'context_seen')
TABLE = 'source_lines'


def values_for(conn, body):
    values = {
        'context': read(body, 'context', 'code'),
        'locale': read(body, 'locale', 'choice:zh:en:fr'),
        'transcription': read(body, 'transcription', 'text'),
        'paragraph': read(body, 'paragraph', 'int:1:10000'),
        'source_ref': read(body, 'source_ref', 'code'),
        'confirmed': read(body, 'confirmed', 'flag'),
        'certainty': read(body, 'certainty', 'real:0:1'),
        'context_seen': read(body, 'context_seen', 'int:1:1000000'),
    }
    require(conn, 'survey_contexts', values['context'], live=True)

    return values


def current(conn, body, role):
    """Return the current record, including explicit withdrawal state."""
    return require(conn, TABLE, read(body, 'code', 'code'))


def revisions(conn, body, role):
    item = current(conn, body, role)
    records = rows(conn, """SELECT revision, actor_role, action, recorded_at, snapshot
        FROM source_lines_revisions WHERE code=? ORDER BY revision DESC""", (item['code'],))
    for row in records:
        row['snapshot'] = json.loads(row['snapshot'])
    return {'code': item['code'], 'revisions': records}


def remember(conn, code, role, action):
    item = require(conn, TABLE, code)
    snapshot = json.dumps(item, ensure_ascii=False, sort_keys=True)
    conn.execute(
        "INSERT INTO source_lines_revisions(code, revision, actor_role, action, snapshot) VALUES (?,?,?,?,?)",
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
        'INSERT INTO source_lines(code, context, locale, transcription, paragraph, source_ref, confirmed, certainty, context_seen) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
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
        'UPDATE source_lines SET context=?, locale=?, transcription=?, paragraph=?, source_ref=?, confirmed=?, certainty=?, context_seen=?, revision=revision+1 WHERE code=?',
        (*(values[name] for name in FIELDS), previous['code']),
    )
    return remember(conn, previous['code'], role, 'revised')


def withdraw(conn, body, role):
    expect(body, ('code', 'if_revision'))
    previous = checked_revision(conn, body)
    conn.execute(
        'UPDATE source_lines SET withdrawn=1, revision=revision+1 WHERE code=?',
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
    matches = rows(conn, f'SELECT * FROM source_lines WHERE {where_sql} ORDER BY code LIMIT ?', (*values, limit + 1))
    return {'items': matches[:limit], 'next': matches[limit-1]['code'] if len(matches) > limit else None}


def values_for_filter(column, body):
    policies = {'context': 'code', 'locale': 'choice:zh:en:fr', 'transcription': 'text', 'paragraph': 'int:1:10000', 'source_ref': 'code', 'confirmed': 'flag', 'certainty': 'real:0:1', 'context_seen': 'int:1:1000000'}
    return read(body, column, policies[column])


def evaluate(conn, body, role):
    line = require(conn,TABLE,read(body,'code','code'))
    context = require(conn,'survey_contexts',line['context'])
    if line['withdrawn'] or context['withdrawn'] or not line['confirmed'] or line['context_seen']!=context['revision']:
        return {'status':'needs_transcription','eligible':False}
    tolerance = read(body,'minimum_confidence','real:0:1',default=0.8)
    if line['certainty']<tolerance:
        return {'status':'unclear_source','eligible':False}
    return {'status':'citable','eligible':True,'paragraph':line['paragraph'],'source':line['source_ref'],
            'locale':line['locale'],'line_revision':line['revision'],'context_revision':context['revision']}
