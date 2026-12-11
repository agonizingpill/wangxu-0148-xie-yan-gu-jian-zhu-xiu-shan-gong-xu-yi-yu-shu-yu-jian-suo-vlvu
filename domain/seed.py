"""Seed a new catalog and replay the local service in an isolated store."""
import json
from pathlib import Path

from domain.commands import OPERATIONS
from domain import survey_contexts, source_lines, term_senses, translation_decisions, citation_requests
from domain import collation
from runtime.errors import BusinessError

DAY = Path(__file__).resolve().parents[1] / "fixtures" / "day.json"


def sample():
    return json.loads(DAY.read_text(encoding="utf-8"))


def seed(conn):
    catalog = sample()['catalog']
    existing = conn.execute("SELECT value FROM service_metadata WHERE name='demo_catalog'").fetchone()
    result = {name: len(records) for name, records in catalog.items()}
    # 梁端勘录 64 行目录自带幂等守卫；第二次 seed 保留在线撤签等修订。
    result.update(collation.seed_catalog(conn))
    if existing is not None:
        return result
    for body in catalog['survey_contexts']:
        survey_contexts.register(conn, body, "admin")
    for body in catalog['source_lines']:
        source_lines.register(conn, body, "admin")
    for body in catalog['term_senses']:
        term_senses.register(conn, body, "admin")
    for body in catalog['translation_decisions']:
        translation_decisions.register(conn, body, "admin")
    for body in catalog['citation_requests']:
        citation_requests.register(conn, body, "admin")
    conn.execute("INSERT INTO service_metadata(name, value) VALUES ('demo_catalog', 'ready')")
    return result


def demo(conn):
    transcript = []
    for label, command, role, body, expected in sample()['steps']:
        handler, roles = OPERATIONS[command]
        assert role in roles
        try:
            response = handler(conn, body, role)
        except BusinessError as error:
            response = error.payload()
        for field, value in expected.items():
            if response.get(field) != value:
                raise RuntimeError(f'{label}: {field} expected {value!r}, actual {response.get(field)!r}')
        transcript.append({'stage': label, 'command': command, 'request': body, 'result': response})
    return {'transcript': transcript}
