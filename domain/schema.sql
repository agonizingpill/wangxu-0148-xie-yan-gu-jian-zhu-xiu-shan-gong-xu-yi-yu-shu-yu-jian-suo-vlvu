-- Current survey-context and immutable revision evidence.
CREATE TABLE survey_contexts (
    code TEXT PRIMARY KEY NOT NULL
        CHECK (length(code) BETWEEN 1 AND 60),
    revision INTEGER NOT NULL DEFAULT 1
        CHECK (revision >= 1),
    withdrawn INTEGER NOT NULL DEFAULT 0
        CHECK (withdrawn IN (0, 1)),
    building TEXT NOT NULL CHECK (length(building) BETWEEN 1 AND 500),
    part TEXT NOT NULL CHECK (part IN ('lintel', 'plinth', 'panel')),
    phase TEXT NOT NULL CHECK (phase IN ('recording', 'inspection', 'finishing')),
    sheet TEXT NOT NULL CHECK (length(sheet) BETWEEN 1 AND 500),
    district TEXT NOT NULL CHECK (length(district) BETWEEN 1 AND 500),
    seen_day INTEGER NOT NULL CHECK (seen_day BETWEEN 1 AND 1000000)
);
CREATE INDEX survey_contexts_lookup
    ON survey_contexts (building, withdrawn, code);
CREATE TABLE survey_contexts_revisions (
    code TEXT NOT NULL
        REFERENCES survey_contexts(code),
    revision INTEGER NOT NULL CHECK (revision >= 1),
    actor_role TEXT NOT NULL
        CHECK (actor_role IN ('admin','operator','viewer')),
    action TEXT NOT NULL
        CHECK (action IN ('registered', 'revised', 'withdrawn')),
    snapshot TEXT NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (code, revision)
);
CREATE TRIGGER survey_contexts_revision_increments
BEFORE UPDATE ON survey_contexts
FOR EACH ROW
WHEN NEW.revision <> OLD.revision + 1 OR NEW.code <> OLD.code
BEGIN
    SELECT RAISE(ABORT, 'invalid revision step');
END;
CREATE TRIGGER survey_contexts_no_restore_on_update
BEFORE UPDATE ON survey_contexts
FOR EACH ROW
WHEN OLD.withdrawn = 1
BEGIN
    SELECT RAISE(ABORT, 'withdrawn references are read-only');
END;
