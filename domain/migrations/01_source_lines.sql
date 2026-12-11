-- Current survey-line and immutable revision evidence.
CREATE TABLE source_lines (
    code TEXT PRIMARY KEY NOT NULL
        CHECK (length(code) BETWEEN 1 AND 60),
    revision INTEGER NOT NULL DEFAULT 1
        CHECK (revision >= 1),
    withdrawn INTEGER NOT NULL DEFAULT 0
        CHECK (withdrawn IN (0, 1)),
    context TEXT NOT NULL REFERENCES survey_contexts(code) CHECK (length(context) BETWEEN 1 AND 500),
    locale TEXT NOT NULL CHECK (locale IN ('zh', 'en', 'fr')),
    transcription TEXT NOT NULL CHECK (length(transcription) BETWEEN 1 AND 500),
    paragraph INTEGER NOT NULL CHECK (paragraph BETWEEN 1 AND 10000),
    source_ref TEXT NOT NULL CHECK (length(source_ref) BETWEEN 1 AND 500),
    confirmed INTEGER NOT NULL CHECK (confirmed IN (0, 1)),
    certainty REAL NOT NULL CHECK (certainty BETWEEN 0 AND 1),
    context_seen INTEGER NOT NULL CHECK (context_seen BETWEEN 1 AND 1000000)
);
CREATE INDEX source_lines_lookup
    ON source_lines (context, withdrawn, code);
CREATE TABLE source_lines_revisions (
    code TEXT NOT NULL
        REFERENCES source_lines(code),
    revision INTEGER NOT NULL CHECK (revision >= 1),
    actor_role TEXT NOT NULL
        CHECK (actor_role IN ('admin','operator','viewer')),
    action TEXT NOT NULL
        CHECK (action IN ('registered', 'revised', 'withdrawn')),
    snapshot TEXT NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (code, revision)
);
CREATE TRIGGER source_lines_revision_increments
BEFORE UPDATE ON source_lines
FOR EACH ROW
WHEN NEW.revision <> OLD.revision + 1 OR NEW.code <> OLD.code
BEGIN
    SELECT RAISE(ABORT, 'invalid revision step');
END;
CREATE TRIGGER source_lines_no_restore_on_update
BEFORE UPDATE ON source_lines
FOR EACH ROW
WHEN OLD.withdrawn = 1
BEGIN
    SELECT RAISE(ABORT, 'withdrawn references are read-only');
END;
