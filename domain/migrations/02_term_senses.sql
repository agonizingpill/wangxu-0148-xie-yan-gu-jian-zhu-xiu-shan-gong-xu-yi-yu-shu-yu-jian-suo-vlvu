-- Current term-sense and immutable revision evidence.
CREATE TABLE term_senses (
    code TEXT PRIMARY KEY NOT NULL
        CHECK (length(code) BETWEEN 1 AND 60),
    revision INTEGER NOT NULL DEFAULT 1
        CHECK (revision >= 1),
    withdrawn INTEGER NOT NULL DEFAULT 0
        CHECK (withdrawn IN (0, 1)),
    locale TEXT NOT NULL CHECK (locale IN ('zh', 'en', 'fr')),
    phrase TEXT NOT NULL CHECK (length(phrase) BETWEEN 1 AND 500),
    source_line TEXT NOT NULL REFERENCES source_lines(code) CHECK (length(source_line) BETWEEN 1 AND 500),
    lexical_note TEXT NOT NULL CHECK (length(lexical_note) BETWEEN 1 AND 500),
    canonical TEXT NOT NULL CHECK (length(canonical) BETWEEN 1 AND 500),
    domain_weight REAL NOT NULL CHECK (domain_weight BETWEEN 0 AND 1),
    source_seen INTEGER NOT NULL CHECK (source_seen BETWEEN 1 AND 1000000)
);
CREATE INDEX term_senses_lookup
    ON term_senses (locale, withdrawn, code);
CREATE TABLE term_senses_revisions (
    code TEXT NOT NULL
        REFERENCES term_senses(code),
    revision INTEGER NOT NULL CHECK (revision >= 1),
    actor_role TEXT NOT NULL
        CHECK (actor_role IN ('admin','operator','viewer')),
    action TEXT NOT NULL
        CHECK (action IN ('registered', 'revised', 'withdrawn')),
    snapshot TEXT NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (code, revision)
);
CREATE TRIGGER term_senses_revision_increments
BEFORE UPDATE ON term_senses
FOR EACH ROW
WHEN NEW.revision <> OLD.revision + 1 OR NEW.code <> OLD.code
BEGIN
    SELECT RAISE(ABORT, 'invalid revision step');
END;
CREATE TRIGGER term_senses_no_restore_on_update
BEFORE UPDATE ON term_senses
FOR EACH ROW
WHEN OLD.withdrawn = 1
BEGIN
    SELECT RAISE(ABORT, 'withdrawn references are read-only');
END;
