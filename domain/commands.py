"""Operating permissions and route names for the service."""
from domain import survey_contexts, source_lines, term_senses, translation_decisions, citation_requests
from domain import collation

ALL = ('admin', 'operator', 'viewer')
TEAM = ('admin', 'operator')
ADMIN = ('admin',)

OPERATIONS = {
    'register-survey-context': (survey_contexts.register, TEAM),
    'revise-survey-context': (survey_contexts.revise, TEAM),
    'withdraw-survey-context': (survey_contexts.withdraw, ADMIN),
    'browse-survey-context': (survey_contexts.browse, ALL),
    'revisions-survey-context': (survey_contexts.revisions, TEAM),
    'get-survey-context': (survey_contexts.current, ALL),
    'compatible-survey-context': (survey_contexts.evaluate, ALL),
    'register-survey-line': (source_lines.register, TEAM),
    'revise-survey-line': (source_lines.revise, TEAM),
    'withdraw-survey-line': (source_lines.withdraw, ADMIN),
    'browse-survey-line': (source_lines.browse, ALL),
    'revisions-survey-line': (source_lines.revisions, TEAM),
    'get-survey-line': (source_lines.current, ALL),
    'check-survey-line': (source_lines.evaluate, ALL),
    'register-term-sense': (term_senses.register, TEAM),
    'revise-term-sense': (term_senses.revise, TEAM),
    'withdraw-term-sense': (term_senses.withdraw, ADMIN),
    'browse-term-sense': (term_senses.browse, ALL),
    'revisions-term-sense': (term_senses.revisions, TEAM),
    'get-term-sense': (term_senses.current, ALL),
    'search-repair-senses': (term_senses.evaluate, ALL),
    'register-rendering-decision': (translation_decisions.register, TEAM),
    'revise-rendering-decision': (translation_decisions.revise, TEAM),
    'withdraw-rendering-decision': (translation_decisions.withdraw, ADMIN),
    'browse-rendering-decision': (translation_decisions.browse, ALL),
    'revisions-rendering-decision': (translation_decisions.revisions, TEAM),
    'get-rendering-decision': (translation_decisions.current, ALL),
    'check-rendering-decision': (translation_decisions.evaluate, ALL),
    'register-citation-request': (citation_requests.register, TEAM),
    'revise-citation-request': (citation_requests.revise, TEAM),
    'withdraw-citation-request': (citation_requests.withdraw, ADMIN),
    'browse-citation-request': (citation_requests.browse, ALL),
    'revisions-citation-request': (citation_requests.revisions, TEAM),
    'get-citation-request': (citation_requests.current, ALL),
    'resolve-report-citation': (citation_requests.evaluate, ALL),
}

# 梁端勘录原文登记子系统：校样、正读、校记、查词与撤签幂等路由（含命名别名）。
OPERATIONS.update(collation.OPERATION_ROUTES)

# Mutable evidence, revocations and revisions must be checked on every request.
NO_REPLAY = frozenset(OPERATIONS)
