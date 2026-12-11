"""跨语裁决必须共享词义与部位工序，双边来源仍然可以引用。"""
import json
import math
from runtime.errors import BusinessError
from runtime.records import active, expect, pick, read, require, rows, terms


FIELDS = ('origin', 'destination', 'judgement', 'origin_seen', 'destination_seen', 'reviewer', 'witness')
TABLE = 'translation_decisions'


def values_for(conn, body):
    values = {
        'origin': read(body, 'origin', 'code'),
        'destination': read(body, 'destination', 'code'),
        'judgement': read(body, 'judgement', 'choice:equivalent:narrow:rejected'),
        'origin_seen': read(body, 'origin_seen', 'int:1:1000000'),
        'destination_seen': read(body, 'destination_seen', 'int:1:1000000'),
        'reviewer': read(body, 'reviewer', 'text'),
        'witness': read(body, 'witness', 'text'),
    }
    require(conn, 'term_senses', values['origin'], live=True)
    require(conn, 'term_senses', values['destination'], live=True)
    left = require(conn,'term_senses',values['origin'])
    right = require(conn,'term_senses',values['destination'])
    if left['locale']==right['locale']:
        raise BusinessError('A translated rendering needs different languages')
    return values


def current(conn, body, role):
    """Return the current record, including explicit withdrawal state."""
    return require(conn, TABLE, read(body, 'code', 'code'))


def revisions(conn, body, role):
    item = current(conn, body, role)
    records = rows(conn, """SELECT revision, actor_role, action, recorded_at, snapshot
        FROM translation_decisions_revisions WHERE code=? ORDER BY revision DESC""", (item['code'],))
    for row in records:
        row['snapshot'] = json.loads(row['snapshot'])
    return {'code': item['code'], 'revisions': records}


def remember(conn, code, role, action):
    item = require(conn, TABLE, code)
    snapshot = json.dumps(item, ensure_ascii=False, sort_keys=True)
    conn.execute(
        "INSERT INTO translation_decisions_revisions(code, revision, actor_role, action, snapshot) VALUES (?,?,?,?,?)",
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
        'INSERT INTO translation_decisions(code, origin, destination, judgement, origin_seen, destination_seen, reviewer, witness) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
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
        'UPDATE translation_decisions SET origin=?, destination=?, judgement=?, origin_seen=?, destination_seen=?, reviewer=?, witness=?, revision=revision+1 WHERE code=?',
        (*(values[name] for name in FIELDS), previous['code']),
    )
    return remember(conn, previous['code'], role, 'revised')


def withdraw(conn, body, role):
    expect(body, ('code', 'if_revision'))
    previous = checked_revision(conn, body)
    conn.execute(
        'UPDATE translation_decisions SET withdrawn=1, revision=revision+1 WHERE code=?',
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
    matches = rows(conn, f'SELECT * FROM translation_decisions WHERE {where_sql} ORDER BY code LIMIT ?', (*values, limit + 1))
    return {'items': matches[:limit], 'next': matches[limit-1]['code'] if len(matches) > limit else None}


def values_for_filter(column, body):
    policies = {'origin': 'code', 'destination': 'code', 'judgement': 'choice:equivalent:narrow:rejected', 'origin_seen': 'int:1:1000000', 'destination_seen': 'int:1:1000000', 'reviewer': 'text', 'witness': 'text'}
    return read(body, column, policies[column])


def evaluate(conn, body, role):
    from domain.source_lines import evaluate as proof
    review = require(conn,TABLE,read(body,'code','code'))
    left = require(conn,'term_senses',review['origin']); right = require(conn,'term_senses',review['destination'])
    lines = [require(conn,'source_lines',word['source_line']) for word in (left,right)]
    contexts = [require(conn,'survey_contexts',line['context']) for line in lines]
    certificates = [proof(conn,{'code':line['code']},role) for line in lines]
    current = not review['withdrawn'] and all(cert['eligible'] for cert in certificates) and all(
        not word['withdrawn'] and word['source_seen']==cert.get('line_revision') for word,cert in zip((left,right),certificates))
    versions = (left['revision'],right['revision']) == (review['origin_seen'],review['destination_seen'])
    contexts_equal = (contexts[0]['part'],contexts[0]['phase']) == (contexts[1]['part'],contexts[1]['phase'])
    if not current or not versions:
        return {'status':'revise_evidence','rendering':None}
    if not contexts_equal or review['judgement']!='equivalent' or left['canonical']!=right['canonical']:
        return {'status':'not_equivalent','rendering':None}
    return {'status':'equivalent','rendering':right['phrase'],'witness':review['witness'],
            'decision_revision':review['revision'],'source_locale':left['locale'],'target_locale':right['locale']}
