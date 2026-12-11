-- Current rendering-decision and immutable revision evidence.
CREATE TABLE translation_decisions (
    code TEXT PRIMARY KEY NOT NULL
        CHECK (length(code) BETWEEN 1 AND 60),
    revision INTEGER NOT NULL DEFAULT 1
        CHECK (revision >= 1),
    withdrawn INTEGER NOT NULL DEFAULT 0
        CHECK (withdrawn IN (0, 1)),
    origin TEXT NOT NULL REFERENCES term_senses(code) CHECK (length(origin) BETWEEN 1 AND 500),
    destination TEXT NOT NULL REFERENCES term_senses(code) CHECK (length(destination) BETWEEN 1 AND 500),
    judgement TEXT NOT NULL CHECK (judgement IN ('equivalent', 'narrow', 'rejected')),
    origin_seen INTEGER NOT NULL CHECK (origin_seen BETWEEN 1 AND 1000000),
    destination_seen INTEGER NOT NULL CHECK (destination_seen BETWEEN 1 AND 1000000),
    reviewer TEXT NOT NULL CHECK (length(reviewer) BETWEEN 1 AND 500),
    witness TEXT NOT NULL CHECK (length(witness) BETWEEN 1 AND 500)
);
CREATE INDEX translation_decisions_lookup
    ON translation_decisions (origin, withdrawn, code);
CREATE TABLE translation_decisions_revisions (
    code TEXT NOT NULL
        REFERENCES translation_decisions(code),
    revision INTEGER NOT NULL CHECK (revision >= 1),
    actor_role TEXT NOT NULL
        CHECK (actor_role IN ('admin','operator','viewer')),
    action TEXT NOT NULL
        CHECK (action IN ('registered', 'revised', 'withdrawn')),
    snapshot TEXT NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (code, revision)
);
CREATE TRIGGER translation_decisions_revision_increments
BEFORE UPDATE ON translation_decisions
FOR EACH ROW
WHEN NEW.revision <> OLD.revision + 1 OR NEW.code <> OLD.code
BEGIN
    SELECT RAISE(ABORT, 'invalid revision step');
END;
CREATE TRIGGER translation_decisions_no_restore_on_update
BEFORE UPDATE ON translation_decisions
FOR EACH ROW
WHEN OLD.withdrawn = 1
BEGIN
    SELECT RAISE(ABORT, 'withdrawn references are read-only');
END;
