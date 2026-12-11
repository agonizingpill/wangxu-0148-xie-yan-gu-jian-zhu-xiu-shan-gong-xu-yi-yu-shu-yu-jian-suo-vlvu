-- 梁端勘录原文登记：勘录行、词号、跨拼法别名、署名校样、校记与撤签记录。
-- 词号与行一一对应；任何试过、签过的拼法都留在别名表中，试改收回后仍可查回词号。

CREATE TABLE collation_signers (
    code TEXT PRIMARY KEY NOT NULL CHECK (length(code) BETWEEN 1 AND 60),
    name TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
    role_code TEXT NOT NULL DEFAULT 'custom' CHECK (length(role_code) BETWEEN 1 AND 60),
    role_label TEXT NOT NULL DEFAULT '' CHECK (length(role_label) <= 200),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE collation_lines (
    code TEXT PRIMARY KEY NOT NULL CHECK (length(code) BETWEEN 1 AND 60),
    line_no INTEGER NOT NULL UNIQUE CHECK (line_no BETWEEN 1 AND 100000),
    word_id TEXT NOT NULL UNIQUE CHECK (length(word_id) BETWEEN 1 AND 80),
    source_ref TEXT NOT NULL DEFAULT '' CHECK (length(source_ref) <= 200),
    sheet TEXT NOT NULL DEFAULT '' CHECK (length(sheet) <= 200),
    locale TEXT NOT NULL DEFAULT 'fr' CHECK (locale IN ('zh', 'en', 'fr')),
    base_spelling TEXT NOT NULL CHECK (length(base_spelling) BETWEEN 1 AND 200),
    modern_spelling TEXT NOT NULL DEFAULT '' CHECK (length(modern_spelling) <= 200),
    draft_spelling TEXT NOT NULL CHECK (length(draft_spelling) BETWEEN 1 AND 200),
    base_verified INTEGER NOT NULL DEFAULT 1 CHECK (base_verified IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'registered'
        CHECK (status IN ('registered', 'selected', 'succession', 'base_fallback', 'retracted')),
    selection_policy TEXT NOT NULL DEFAULT '' CHECK (length(selection_policy) <= 80),
    selected_by TEXT NOT NULL DEFAULT '' CHECK (length(selected_by) <= 80),
    canonical_source TEXT NOT NULL DEFAULT 'base' CHECK (canonical_source IN ('proof', 'base')),
    canonical_proof_code TEXT NOT NULL DEFAULT '' CHECK (length(canonical_proof_code) <= 60),
    canonical_signer_name TEXT NOT NULL DEFAULT '' CHECK (length(canonical_signer_name) <= 120),
    canonical_spelling TEXT NOT NULL DEFAULT '' CHECK (length(canonical_spelling) BETWEEN 1 AND 200),
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX collation_lines_line_no ON collation_lines(line_no);
CREATE INDEX collation_lines_word_id ON collation_lines(word_id);
CREATE INDEX collation_lines_status ON collation_lines(status);
CREATE INDEX collation_lines_canonical ON collation_lines(canonical_spelling);

CREATE TABLE collation_spellings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    word_id TEXT NOT NULL CHECK (length(word_id) BETWEEN 1 AND 80),
    line_code TEXT NOT NULL REFERENCES collation_lines(code),
    spelling TEXT NOT NULL CHECK (length(spelling) BETWEEN 1 AND 200),
    folded TEXT NOT NULL CHECK (length(folded) BETWEEN 1 AND 200),
    provenance TEXT NOT NULL
        CHECK (provenance IN ('base', 'draft', 'trial', 'proof', 'canonical')),
    proof_code TEXT NOT NULL DEFAULT '' CHECK (length(proof_code) <= 60),
    signer_code TEXT NOT NULL DEFAULT '' CHECK (length(signer_code) <= 60),
    created_seq INTEGER NOT NULL DEFAULT 0 CHECK (created_seq >= 0),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (word_id, spelling)
);
CREATE INDEX collation_spellings_exact ON collation_spellings(spelling);
CREATE INDEX collation_spellings_folded ON collation_spellings(folded);
CREATE INDEX collation_spellings_word ON collation_spellings(word_id);
CREATE INDEX collation_spellings_line ON collation_spellings(line_code);

CREATE TABLE collation_proofs (
    proof_code TEXT PRIMARY KEY NOT NULL CHECK (length(proof_code) BETWEEN 1 AND 80),
    line_code TEXT NOT NULL REFERENCES collation_lines(code),
    seq INTEGER NOT NULL CHECK (seq >= 1),
    signer_code TEXT NOT NULL REFERENCES collation_signers(code),
    signer_name TEXT NOT NULL CHECK (length(signer_name) BETWEEN 1 AND 120),
    role_code TEXT NOT NULL DEFAULT 'custom' CHECK (length(role_code) <= 60),
    role_label TEXT NOT NULL DEFAULT '' CHECK (length(role_label) <= 200),
    reading_kind TEXT NOT NULL DEFAULT 'other'
        CHECK (reading_kind IN ('manuscript', 'modern_dictionary', 'other')),
    spelling TEXT NOT NULL CHECK (length(spelling) BETWEEN 1 AND 200),
    signed INTEGER NOT NULL DEFAULT 1 CHECK (signed IN (0, 1)),
    ever_adopted INTEGER NOT NULL DEFAULT 0 CHECK (ever_adopted IN (0, 1)),
    adoption_seq INTEGER NOT NULL DEFAULT 0 CHECK (adoption_seq >= 0),
    withdrawal_record_id TEXT NOT NULL DEFAULT '' CHECK (length(withdrawal_record_id) <= 120),
    signed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    withdrawn_at TEXT,
    UNIQUE (line_code, seq),
    UNIQUE (line_code, signer_code)
);
CREATE INDEX collation_proofs_line_seq ON collation_proofs(line_code, seq);
CREATE INDEX collation_proofs_signer ON collation_proofs(signer_code);
CREATE INDEX collation_proofs_withdrawal ON collation_proofs(withdrawal_record_id);

CREATE TABLE collation_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    line_code TEXT NOT NULL REFERENCES collation_lines(code),
    seq INTEGER NOT NULL CHECK (seq >= 1),
    kind TEXT NOT NULL CHECK (length(kind) BETWEEN 1 AND 40),
    actor TEXT NOT NULL DEFAULT '' CHECK (length(actor) <= 120),
    signer_code TEXT NOT NULL DEFAULT '' CHECK (length(signer_code) <= 60),
    signer_name TEXT NOT NULL DEFAULT '' CHECK (length(signer_name) <= 120),
    proof_code TEXT NOT NULL DEFAULT '' CHECK (length(proof_code) <= 80),
    spelling TEXT NOT NULL DEFAULT '' CHECK (length(spelling) <= 200),
    adoption_result TEXT NOT NULL DEFAULT '' CHECK (length(adoption_result) <= 40),
    record_id TEXT NOT NULL DEFAULT '' CHECK (length(record_id) <= 120),
    message TEXT NOT NULL DEFAULT '' CHECK (length(message) <= 500),
    detail_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (line_code, seq)
);
CREATE INDEX collation_notes_line_seq ON collation_notes(line_code, seq);
CREATE INDEX collation_notes_record ON collation_notes(record_id);

CREATE TABLE collation_withdrawals (
    record_id TEXT PRIMARY KEY NOT NULL CHECK (length(record_id) BETWEEN 1 AND 120),
    line_code TEXT NOT NULL REFERENCES collation_lines(code),
    proof_code TEXT NOT NULL REFERENCES collation_proofs(proof_code),
    signer_code TEXT NOT NULL CHECK (length(signer_code) <= 60),
    request_digest TEXT NOT NULL CHECK (length(request_digest) = 64),
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX collation_withdrawals_proof ON collation_withdrawals(proof_code);
CREATE INDEX collation_withdrawals_line ON collation_withdrawals(line_code);

-- 一行撤签只有一份生效记录；同一撤签记录重试在应用层按 record_id 幂等回放。
CREATE UNIQUE INDEX collation_withdrawals_proof_unique
    ON collation_withdrawals(proof_code);
