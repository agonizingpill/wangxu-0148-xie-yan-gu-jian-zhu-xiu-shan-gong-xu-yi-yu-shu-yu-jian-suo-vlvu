"""按部位和实际工序选择报告语境，不用同建筑名代替语境。"""
import json
import math
from runtime.errors import BusinessError
from runtime.records import active, expect, pick, read, require, rows, terms


FIELDS = ('building', 'part', 'phase', 'sheet', 'district', 'seen_day')
TABLE = 'survey_contexts'


def values_for(conn, body):
    values = {
        'building': read(body, 'building', 'text'),
        'part': read(body, 'part', 'choice:lintel:plinth:panel'),
        'phase': read(body, 'phase', 'choice:recording:inspection:finishing'),
        'sheet': read(body, 'sheet', 'code'),
        'district': read(body, 'district', 'code'),
        'seen_day': read(body, 'seen_day', 'int:1:1000000'),
    }

    return values


def current(conn, body, role):
    """Return the current record, including explicit withdrawal state."""
    return require(conn, TABLE, read(body, 'code', 'code'))


def revisions(conn, body, role):
    item = current(conn, body, role)
    records = rows(conn, """SELECT revision, actor_role, action, recorded_at, snapshot
        FROM survey_contexts_revisions WHERE code=? ORDER BY revision DESC""", (item['code'],))
    for row in records:
        row['snapshot'] = json.loads(row['snapshot'])
    return {'code': item['code'], 'revisions': records}


def remember(conn, code, role, action):
    item = require(conn, TABLE, code)
    snapshot = json.dumps(item, ensure_ascii=False, sort_keys=True)
    conn.execute(
        "INSERT INTO survey_contexts_revisions(code, revision, actor_role, action, snapshot) VALUES (?,?,?,?,?)",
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
        'INSERT INTO survey_contexts(code, building, part, phase, sheet, district, seen_day) VALUES (?, ?, ?, ?, ?, ?, ?)',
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
        'UPDATE survey_contexts SET building=?, part=?, phase=?, sheet=?, district=?, seen_day=?, revision=revision+1 WHERE code=?',
        (*(values[name] for name in FIELDS), previous['code']),
    )
    return remember(conn, previous['code'], role, 'revised')


def withdraw(conn, body, role):
    expect(body, ('code', 'if_revision'))
    previous = checked_revision(conn, body)
    conn.execute(
        'UPDATE survey_contexts SET withdrawn=1, revision=revision+1 WHERE code=?',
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
    matches = rows(conn, f'SELECT * FROM survey_contexts WHERE {where_sql} ORDER BY code LIMIT ?', (*values, limit + 1))
    return {'items': matches[:limit], 'next': matches[limit-1]['code'] if len(matches) > limit else None}


def values_for_filter(column, body):
    policies = {'building': 'text', 'part': 'choice:lintel:plinth:panel', 'phase': 'choice:recording:inspection:finishing', 'sheet': 'code', 'district': 'code', 'seen_day': 'int:1:1000000'}
    return read(body, column, policies[column])


def evaluate(conn, body, role):
    context = require(conn,TABLE,read(body,'code','code'))
    part = read(body,'part','choice:lintel:plinth:panel')
    phase = read(body,'phase','choice:recording:inspection:finishing')
    if context['withdrawn']:
        return {'status':'archive_only','match':False}
    mismatch = [field for field,value in {'part':part,'phase':phase}.items() if context[field]!=value]
    return {'status':'matched' if not mismatch else 'different_context','match':not mismatch,
            'differences':mismatch,'context_revision':context['revision'],'sheet':context['sheet']}
