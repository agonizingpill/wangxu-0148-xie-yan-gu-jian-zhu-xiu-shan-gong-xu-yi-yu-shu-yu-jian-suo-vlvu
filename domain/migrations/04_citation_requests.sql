-- Current citation-request and immutable revision evidence.
CREATE TABLE citation_requests (
    code TEXT PRIMARY KEY NOT NULL
        CHECK (length(code) BETWEEN 1 AND 60),
    revision INTEGER NOT NULL DEFAULT 1
        CHECK (revision >= 1),
    withdrawn INTEGER NOT NULL DEFAULT 0
        CHECK (withdrawn IN (0, 1)),
    context TEXT NOT NULL REFERENCES survey_contexts(code) CHECK (length(context) BETWEEN 1 AND 500),
    term TEXT NOT NULL CHECK (length(term) BETWEEN 1 AND 500),
    source_locale TEXT NOT NULL CHECK (source_locale IN ('zh', 'en', 'fr')),
    target_locale TEXT NOT NULL CHECK (target_locale IN ('zh', 'en', 'fr')),
    decision TEXT NOT NULL REFERENCES translation_decisions(code) CHECK (length(decision) BETWEEN 1 AND 500),
    decision_seen INTEGER NOT NULL CHECK (decision_seen BETWEEN 1 AND 1000000),
    publication TEXT NOT NULL CHECK (length(publication) BETWEEN 1 AND 500)
);
CREATE INDEX citation_requests_lookup
    ON citation_requests (context, withdrawn, code);
CREATE TABLE citation_requests_revisions (
    code TEXT NOT NULL
        REFERENCES citation_requests(code),
    revision INTEGER NOT NULL CHECK (revision >= 1),
    actor_role TEXT NOT NULL
        CHECK (actor_role IN ('admin','operator','viewer')),
    action TEXT NOT NULL
        CHECK (action IN ('registered', 'revised', 'withdrawn')),
    snapshot TEXT NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (code, revision)
);
CREATE TRIGGER citation_requests_revision_increments
BEFORE UPDATE ON citation_requests
FOR EACH ROW
WHEN NEW.revision <> OLD.revision + 1 OR NEW.code <> OLD.code
BEGIN
    SELECT RAISE(ABORT, 'invalid revision step');
END;
CREATE TRIGGER citation_requests_no_restore_on_update
BEFORE UPDATE ON citation_requests
FOR EACH ROW
WHEN OLD.withdrawn = 1
BEGIN
    SELECT RAISE(ABORT, 'withdrawn references are read-only');
END;
