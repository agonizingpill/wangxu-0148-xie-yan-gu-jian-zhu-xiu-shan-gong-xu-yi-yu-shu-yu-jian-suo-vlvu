"""梁端勘录原文登记：署名校样、检索系统定正读、按行翻校记与撤签接续。

业务不变量
----------
1. 每行勘录底稿有唯一词号；底稿拼法、试改拼法、两份校样原拼都进入拼写别名表，
   试改收回（还原底稿）后，任一种拼法仍能查回同一个词号。
2. 同一行收齐两份署名校样（甲照录手稿、乙照现行词典），由整理室检索系统按固定
   规则选一份正读；两种拼法查到的词号与正读完全一致。
3. 校记按原行号保存每份校样的署名、原拼与采用结果；未采用者同样对得上人。
4. 撤签记录按记录号幂等：同一份撤签重试只生效一次。正读校者撤签而另一份仍签名时，
   另一份接作正读，历史保留“曾采用、后撤签”。两人都撤签则回到核读底稿拼法，
   并撤回原文核读，该行不再作为查词凭据。

所有处理函数签名与 runtime.dispatch 的命令处理器一致：``handler(conn, body, role)``。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import tempfile
import time
import unicodedata
from pathlib import Path

from runtime import storage
from runtime.errors import BusinessError
from runtime.records import rows

BASE = Path(__file__).resolve().parents[1]

# ---------------------------------------------------------------------------
# 角色与选择策略
# ---------------------------------------------------------------------------

READ_ROLES = ("admin", "operator", "viewer")
TEAM_ROLES = ("admin", "operator")
ADMIN_ROLES = ("admin",)

POLICY_MANUSCRIPT_FIRST = "retrieval-manuscript-fidelity-v1"
POLICY_MODERN_FIRST = "retrieval-dictionary-form-v1"
POLICY_EARLIEST = "retrieval-earliest-proof-v1"
DEFAULT_POLICY = POLICY_MANUSCRIPT_FIRST

POLICY_RULES = {
    POLICY_MANUSCRIPT_FIRST: "优先与核读底稿逐字一致的署名校样（手稿编目员），其次手稿类校样，再次最早提交的校样",
    POLICY_MODERN_FIRST: "优先与现行词典拼法一致的署名校样（法文编辑），其次现代词典类校样，再次最早提交的校样",
    POLICY_EARLIEST: "在仍有签名的校样中按提交顺序取第一份",
}

# 两位固定校者：甲是手稿编目员（逐字对底本），乙是法文编辑（今天的拼法）。
SIGNERS = [
    {
        "code": "SIGN-JIA",
        "name": "甲",
        "role_code": "manuscript_cataloger",
        "role_label": "手稿编目员",
        "aliases": ("jia", "Jia", "甲", "校者甲", "甲校者", "手稿编目员",
                    "manuscript_cataloger", "cataloger", "cataloguer"),
    },
    {
        "code": "SIGN-YI",
        "name": "乙",
        "role_code": "french_editor",
        "role_label": "法文编辑",
        "aliases": ("yi", "Yi", "乙", "校者乙", "乙校者", "法文编辑",
                    "french_editor", "editor", "redacteur"),
    },
]
SIGNER_ALIAS_MAP = {}
for _signer in SIGNERS:
    for _alias in _signer["aliases"] + (_signer["code"],):
        SIGNER_ALIAS_MAP[_alias] = _signer["code"]
        SIGNER_ALIAS_MAP[_alias.strip().casefold()] = _signer["code"]
SIGNER_BY_CODE = {s["code"]: s for s in SIGNERS}

# 梁端勘录 64 行底稿：(手稿/旧拼, 现行词典/今拼, 词义注)。第 1 行即 clef / clé。
CATALOG_PAIRS = [
    ("clef", "clé", "梁端拱键石（钥石）"),
    ("lintel", "linteau", "梁端过梁横木"),
    ("chevestre", "chevêtre", "梁端夹梁"),
    ("coing", "coin", "梁端木楔"),
    ("chesne", "chêne", "橡木"),
    ("fresne", "frêne", "白蜡木"),
    ("hestre", "hêtre", "山毛榉"),
    ("chastaignier", "châtaignier", "栗木"),
    ("esquerre", "équerre", "木工角尺"),
    ("establi", "établi", "木工台"),
    ("eschelle", "échelle", "施工梯架"),
    ("estai", "étai", "临时顶撑"),
    ("estançon", "étançon", "立柱撑"),
    ("eschafaut", "échafaud", "脚手架"),
    ("estresillon", "étrésillon", "斜撑"),
    ("plastre", "plâtre", "灰泥"),
    ("faiste", "faîte", "屋脊"),
    ("toict", "toit", "屋顶"),
    ("joinct", "joint", "榫接缝"),
    ("appuy", "appui", "支承点"),
    ("cueur", "cœur", "木心"),
    ("voute", "voûte", "拱顶"),
    ("goutiere", "gouttière", "檐槽"),
    ("sabliere", "sablière", "墙顶卧梁"),
    ("poincon", "poinçon", "戳柱"),
    ("chainage", "chaînage", "拉结链"),
    ("poultre", "poutre", "大梁"),
    ("charpante", "charpente", "屋架"),
    ("soulive", "solive", "楼板搁栅"),
    ("cheveron", "chevron", "屋椽条"),
    ("entret", "entrait", "屋架系梁"),
    ("mortoise", "mortaise", "榫眼"),
    ("chevile", "cheville", "木销"),
    ("goupile", "goupille", "销钉"),
    ("mailet", "maillet", "木槌"),
    ("martel", "marteau", "铁锤"),
    ("herminete", "herminette", "锛子"),
    ("rabaut", "rabot", "木工刨"),
    ("sie", "scie", "锯"),
    ("cisel", "ciseau", "凿子"),
    ("epaulement", "épaulement", "榫肩"),
    ("embrevement", "embrèvement", "槽口接合"),
    ("abou", "about", "木料对接端"),
    ("assamblage", "assemblage", "榫拼合"),
    ("gont", "gond", "铰链轴"),
    ("serreure", "serrure", "门锁"),
    ("modillion", "modillon", "檐下托座"),
    ("fluron", "fleuron", "雕花饰件"),
    ("clavel", "claveau", "拱楔石"),
    ("contrefert", "contrefort", "扶壁"),
    ("cindre", "cintre", "拱架"),
    ("eschalier", "escalier", "楼梯"),
    ("potiau", "poteau", "立柱"),
    ("semele", "semelle", "垫底木"),
    ("muraliere", "muralière", "墙身梁"),
    ("fondacion", "fondation", "基础"),
    ("pignion", "pignon", "山墙"),
    ("facade", "façade", "立面"),
    ("baye", "baie", "墙洞"),
    ("appentiz", "appentis", "单坡棚顶"),
    ("auven", "auvent", "雨棚"),
    ("galerye", "galerie", "廊道"),
    ("tuille", "tuile", "屋面瓦"),
    ("hordis", "hourdis", "墙体填层"),
]
CATALOG_SIZE = len(CATALOG_PAIRS)
assert CATALOG_SIZE == 64, CATALOG_SIZE
_identical = [pair for pair in CATALOG_PAIRS if pair[0] == pair[1]]
assert not _identical, f"存在无新旧拼法差异的行: {_identical}"
_all_spellings = [s for pair in CATALOG_PAIRS for s in pair[:2]]
assert len(set(_all_spellings)) == len(_all_spellings), "目录拼法存在跨词重复"

_MISSING = object()
_SPELLING_RE = re.compile(r"^[^\s]{1,200}$")


# ---------------------------------------------------------------------------
# 文本与输入辅助
# ---------------------------------------------------------------------------

def fold_spelling(value) -> str:
    """NFKD 去音符 + casefold，使 clé/cle 之类可按折叠形互查（但不合并 clef/cle）。"""
    text = unicodedata.normalize("NFKD", str(value))
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return " ".join(text.casefold().split())


def digest_body(body) -> str:
    return hashlib.sha256(
        json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def pick(body, names, default=_MISSING):
    """按候选字段名取第一个非 None 值，兼容不同调用方的命名。"""
    if not isinstance(body, dict):
        raise BusinessError("Command body must be an object", 400, code="invalid_record")
    for name in names:
        if name in body and body[name] is not None and body[name] != "":
            return body[name]
    if default is not _MISSING:
        return default
    raise BusinessError("缺少必填字段: " + " / ".join(names), 400, code="missing_field")


def clean_spelling(value, field="spelling") -> str:
    if not isinstance(value, str):
        raise BusinessError(f"{field} 必须是拼法字符串", 400, code="invalid_field")
    cleaned = " ".join(unicodedata.normalize("NFC", value).split())
    if not _SPELLING_RE.fullmatch(cleaned) or not cleaned.isprintable():
        raise BusinessError(f"{field} 拼法不合法", 400, code="invalid_field")
    return cleaned


def as_int(value, field, *, minimum=1, maximum=100000):
    if isinstance(value, bool):
        raise BusinessError(f"{field} 必须是整数", 400, code="invalid_field")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise BusinessError(f"{field} 必须是整数", 400, code="invalid_field") from None
    if not minimum <= number <= maximum:
        raise BusinessError(f"{field} 超出范围", 400, code="invalid_field")
    return number


def as_flag(value, default=1) -> int:
    if value is None:
        return default
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int) and value in (0, 1):
        return value
    if isinstance(value, str) and value.strip() in ("0", "1", "true", "false", "yes", "no"):
        return 0 if value.strip().lower() in ("0", "false", "no") else 1
    raise BusinessError("标志位必须是 0/1", 400, code="invalid_field")


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


# ---------------------------------------------------------------------------
# 署名 / 行定位 / 校记与别名写入
# ---------------------------------------------------------------------------

def resolve_signer(conn, body):
    """解析署名校者；固定两位校者用规范码，临时署名自动建档，保证校记对得上人。"""
    raw_code = pick(body, ("signer_code", "signer_id", "signer", "signatory",
                          "signatory_code", "校者", "署名码"), None)
    raw_name = pick(body, ("signer_name", "name", "author", "signature",
                           "signed_by", "signatory_name", "signer_name_zh",
                           "署名", "校者姓名"), None)
    candidate = raw_code if raw_code is not None else raw_name

    def match_alias(value):
        if value is None:
            return None
        text = str(value).strip()
        if text in SIGNER_ALIAS_MAP:
            return SIGNER_ALIAS_MAP[text]
        folded = fold_spelling(text)
        if folded in SIGNER_ALIAS_MAP:
            return SIGNER_ALIAS_MAP[folded]
        for alias, code in SIGNER_ALIAS_MAP.items():
            if alias and alias in text:
                return code
        row = conn.execute("SELECT code FROM collation_signers WHERE name=?", (text,)).fetchone()
        return row["code"] if row else None

    code = match_alias(candidate)
    if code is None and raw_name is not None:
        code = match_alias(raw_name)
    if code is not None and code in SIGNER_BY_CODE:
        return dict(conn.execute("SELECT * FROM collation_signers WHERE code=?", (code,)).fetchone())

    name = str(raw_name if raw_name is not None else candidate).strip()
    name = " ".join(unicodedata.normalize("NFC", name).split())
    if not 1 <= len(name) <= 120 or not name.isprintable():
        raise BusinessError("署名不合法", 400, code="invalid_field")
    existing = conn.execute("SELECT * FROM collation_signers WHERE name=?", (name,)).fetchone()
    if existing:
        return dict(existing)
    role_label = str(pick(body, ("role_label", "role", "title", "function", "身份", "角色"),
                          "自定义校者") or "自定义校者")[:200]
    role_code = str(pick(body, ("role_code", "reading_role"), "custom") or "custom")[:60]
    code = "SIGN-CUSTOM-" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:12]
    conn.execute(
        "INSERT INTO collation_signers(code,name,role_code,role_label) VALUES (?,?,?,?)",
        (code, name, role_code, role_label),
    )
    return dict(conn.execute("SELECT * FROM collation_signers WHERE code=?", (code,)).fetchone())


def ensure_seed_signers(conn):
    for signer in SIGNERS:
        conn.execute(
            "INSERT OR IGNORE INTO collation_signers(code,name,role_code,role_label) VALUES (?,?,?,?)",
            (signer["code"], signer["name"], signer["role_code"], signer["role_label"]),
        )


def locate_line(conn, body):
    """按原行号、登记码、词号或任一拼法定位一行。"""
    code = pick(body, ("line_code", "code", "line_id", "ld_code", "registry_code", "行码"), None)
    if code is not None:
        text = str(code).strip()
        row = conn.execute("SELECT * FROM collation_lines WHERE code=?", (text,)).fetchone()
        if row:
            return dict(row)
        if text.isdigit():
            row = conn.execute("SELECT * FROM collation_lines WHERE line_no=?", (int(text),)).fetchone()
            if row:
                return dict(row)

    line_no = pick(body, ("line_no", "line_number", "original_line_no", "row_number",
                          "line", "row", "hang", "原行号", "行号"), None)
    if line_no is not None:
        number = as_int(line_no, "line_no", maximum=100000)
        row = conn.execute("SELECT * FROM collation_lines WHERE line_no=?", (number,)).fetchone()
        if row:
            return dict(row)

    word_id = pick(body, ("word_id", "word_number", "word_no", "lemma_id", "lemma",
                          "cid", "词号"), None)
    if word_id is not None:
        row = conn.execute("SELECT * FROM collation_lines WHERE word_id=?", (str(word_id),)).fetchone()
        if row:
            return dict(row)

    spelling = pick(body, ("spelling", "query", "reading", "text", "word", "term",
                           "拼法", "查词"), None)
    if spelling is not None:
        hit = find_spelling_rows(conn, clean_spelling(spelling, "query"))
        if hit:
            row = conn.execute("SELECT * FROM collation_lines WHERE code=?",
                               (hit[0]["line_code"],)).fetchone()
            if row:
                return dict(row)

    raise BusinessError("找不到对应的勘录行（请给原行号、行码、词号或拼法）",
                        404, code="unknown_reference")


def find_spelling_rows(conn, spelling):
    folded = fold_spelling(spelling)
    return rows(
        conn,
        """SELECT * FROM collation_spellings
           WHERE spelling=? OR folded=?
           ORDER BY id""",
        (spelling, folded),
    )


def next_note_seq(conn, line_code):
    value = conn.execute("SELECT COALESCE(MAX(seq),0)+1 FROM collation_notes WHERE line_code=?",
                         (line_code,)).fetchone()[0]
    return int(value)


def add_note(conn, line_code, kind, *, actor="", signer=None, proof_code="", spelling="",
             adoption_result="", record_id="", message="", detail=None):
    seq = next_note_seq(conn, line_code)
    if isinstance(signer, dict):
        signer_code = signer.get("code") or signer.get("signer_code") or ""
        signer_name = signer.get("name") or signer.get("signer_name") or ""
    else:
        signer_code, signer_name = "", str(signer or "")
    conn.execute(
        """INSERT INTO collation_notes
           (line_code,seq,kind,actor,signer_code,signer_name,proof_code,spelling,
            adoption_result,record_id,message,detail_json)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (line_code, seq, kind, str(actor or "")[:120],
         signer_code, signer_name,
         proof_code, spelling or "", adoption_result or "", record_id or "",
         str(message or "")[:500], _json(detail or {})),
    )
    return note_dict(conn.execute(
        "SELECT * FROM collation_notes WHERE line_code=? AND seq=?", (line_code, seq)
    ).fetchone())


def add_spelling(conn, word_id, line_code, spelling, provenance, *, proof_code="",
                 signer_code="", created_seq=0):
    """登记一个可检索拼法别名；同一词号同一拼法只存一条（保留首次来源）。"""
    conn.execute(
        """INSERT INTO collation_spellings
           (word_id,line_code,spelling,folded,provenance,proof_code,signer_code,created_seq)
           VALUES (?,?,?,?,?,?,?,?)
           ON CONFLICT(word_id,spelling) DO NOTHING""",
        (word_id, line_code, spelling, fold_spelling(spelling), provenance,
         proof_code, signer_code, created_seq),
    )


# ---------------------------------------------------------------------------
# 选择规则与校记/档案装配
# ---------------------------------------------------------------------------

def signed_proofs(conn, line_code, *, only_signed=False):
    sql = "SELECT * FROM collation_proofs WHERE line_code=?"
    if only_signed:
        sql += " AND signed=1"
    sql += " ORDER BY seq"
    return rows(conn, sql, (line_code,))


def choose_reading(line, proofs, policy=DEFAULT_POLICY):
    """整理室检索系统的确定性选读规则；返回 (proof, 理由)。"""
    candidates = [p for p in proofs if p["signed"] == 1]
    if not candidates:
        return None, "没有仍有签名的校样，正读回到核读底稿拼法"
    if policy not in POLICY_RULES:
        raise BusinessError(f"未知选读策略: {policy}", 400, code="invalid_field")

    def base_match(p):
        return p["spelling"] == line["base_spelling"] or fold_spelling(p["spelling"]) == \
            fold_spelling(line["base_spelling"])

    def modern_match(p):
        return bool(line["modern_spelling"]) and (
            p["spelling"] == line["modern_spelling"]
            or fold_spelling(p["spelling"]) == fold_spelling(line["modern_spelling"]))

    if policy == POLICY_EARLIEST:
        chosen = candidates[0]
    elif policy == POLICY_MODERN_FIRST:
        chosen = next((p for p in candidates if modern_match(p) or p["reading_kind"] == "modern_dictionary"),
                      candidates[0])
    else:  # POLICY_MANUSCRIPT_FIRST
        chosen = next((p for p in candidates if base_match(p) or p["reading_kind"] == "manuscript"),
                      candidates[0])
    return chosen, POLICY_RULES[policy]


def proof_adoption(line, proof):
    canon_code = line["canonical_proof_code"] if line["canonical_source"] == "proof" \
        and line["canonical_proof_code"] else ""
    if proof["signed"] == 1 and proof["proof_code"] == canon_code:
        return "adopted"
    if proof["signed"] == 1 and proof["ever_adopted"] == 1:
        return "adopted_then_superseded"
    if proof["signed"] == 1:
        return "not_adopted"
    if proof["ever_adopted"] == 1:
        return "adopted_then_withdrawn"
    return "withdrawn_not_adopted"


def proof_view(line, proof):
    adoption = proof_adoption(line, proof)
    return {
        "proof_code": proof["proof_code"],
        "code": proof["proof_code"],
        "seq": proof["seq"],
        "line_code": proof["line_code"],
        "signer_code": proof["signer_code"],
        "signer_name": proof["signer_name"],
        "signer": proof["signer_name"],
        "signature": proof["signer_name"],
        "role_code": proof["role_code"],
        "role_label": proof["role_label"],
        "role": proof["role_label"],
        "reading_kind": proof["reading_kind"],
        "kind": proof["reading_kind"],
        "spelling": proof["spelling"],
        "original_spelling": proof["spelling"],
        "submitted_spelling": proof["spelling"],
        "signed": bool(proof["signed"]),
        "signature_valid": bool(proof["signed"]),
        "ever_adopted": bool(proof["ever_adopted"]),
        "adoption_result": adoption,
        "adoption": adoption,
        "adopted": adoption == "adopted",
        "withdrawal_record_id": proof["withdrawal_record_id"],
        "withdrawal_id": proof["withdrawal_record_id"],
        "withdrawn_at": proof["withdrawn_at"],
        "signed_at": proof["signed_at"],
    }


def note_dict(row):
    try:
        detail = json.loads(row["detail_json"] or "{}")
    except (ValueError, TypeError):
        detail = {}
    adoption = row["adoption_result"] or ""
    return {
        "seq": row["seq"],
        "id": row["id"],
        "kind": row["kind"],
        "event": row["kind"],
        "type": row["kind"],
        "actor": row["actor"],
        "signer_code": row["signer_code"],
        "signer_name": row["signer_name"],
        "signer": row["signer_name"] or row["actor"],
        "signature": row["signer_name"],
        "proof_code": row["proof_code"],
        "spelling": row["spelling"],
        "original_spelling": row["spelling"],
        "reading": row["spelling"],
        "adoption_result": adoption,
        "adoption": adoption,
        "record_id": row["record_id"],
        "withdrawal_id": row["record_id"],
        "message": row["message"],
        "detail": detail,
        "recorded_at": row["created_at"],
        "at": row["created_at"],
    }


def canonical_view(line, proofs=None):
    """当前正读视图：来自仍生效的校样；无校样正读时回到底稿拼法。"""
    if line["canonical_source"] == "proof" and line["canonical_proof_code"]:
        return {
            "source": "proof",
            "spelling": line["canonical_spelling"],
            "reading": line["canonical_spelling"],
            "proof_code": line["canonical_proof_code"],
            "signer_code": "",
            "signer_name": line["canonical_signer_name"],
            "signer": line["canonical_signer_name"],
            "signature": line["canonical_signer_name"],
            "signed": True,
            "selected_by": line["selected_by"] or "retrieval-system",
            "policy": line["selection_policy"],
        }
    return {
        "source": "base",
        "spelling": line["base_spelling"],
        "reading": line["base_spelling"],
        "proof_code": "",
        "signer_code": "",
        "signer_name": "",
        "signer": "",
        "signature": "",
        "signed": False,
        "selected_by": "draft-base",
        "policy": line["selection_policy"],
    }


def evidence_eligible(line):
    return int(line["base_verified"] == 1 and line["status"] != "retracted")


def dossier_payload(conn, line):
    line = dict(line)
    proofs = signed_proofs(conn, line["code"])
    notes = rows(conn, "SELECT * FROM collation_notes WHERE line_code=? ORDER BY seq",
                 (line["code"],))
    canon = canonical_view(line, proofs)
    if canon["source"] == "proof" and not canon["signer_name"]:
        chosen = next((p for p in proofs if p["proof_code"] == line["canonical_proof_code"]), None)
        if chosen:
            canon["signer_code"] = chosen["signer_code"]
            canon["signer_name"] = chosen["signer_name"]
            canon["signer"] = chosen["signer_name"]
            canon["signature"] = chosen["signer_name"]
            canon["role_label"] = chosen["role_label"]
    proof_views = [proof_view(line, p) for p in proofs]
    note_views = [note_dict(n) for n in notes]
    eligible = evidence_eligible(line)
    return {
        "line_code": line["code"],
        "code": line["code"],
        "line_no": line["line_no"],
        "line_number": line["line_no"],
        "original_line_no": line["line_no"],
        "word_id": line["word_id"],
        "word_number": line["word_id"],
        "source_ref": line["source_ref"],
        "sheet": line["sheet"],
        "locale": line["locale"],
        "base_spelling": line["base_spelling"],
        "base_reading": line["base_spelling"],
        "manuscript_spelling": line["base_spelling"],
        "modern_spelling": line["modern_spelling"],
        "draft_spelling": line["draft_spelling"],
        "base_verified": int(line["base_verified"]),
        "verification_status": "verified" if line["base_verified"] else "withdrawn",
        "status": line["status"],
        "selection_policy": line["selection_policy"],
        "selected_by": line["selected_by"],
        "selection": {
            "policy": line["selection_policy"],
            "selected_by": line["selected_by"],
            "rule": POLICY_RULES.get(line["selection_policy"], ""),
        },
        "canonical_reading": canon,
        "canonical": canon,
        "chosen_reading": canon,
        "zhengdu": canon,
        "canonical_spelling": line["canonical_spelling"] or line["base_spelling"],
        "canonical_source": line["canonical_source"],
        "canonical_proof_code": line["canonical_proof_code"],
        "canonical_signer_name": line["canonical_signer_name"],
        "evidence_eligible": eligible,
        "citable": bool(eligible),
        "proofs": proof_views,
        "proof_sheets": proof_views,
        "jiaoyang": proof_views,
        "校样": proof_views,
        "notes": note_views,
        "collation_notes": note_views,
        "notes_by_line": note_views,
        "jiaoji": note_views,
        "校记": note_views,
        "revision": line["revision"],
        "created_at": line["created_at"],
        "updated_at": line["updated_at"],
    }


def materialize_selection(conn, line, *, policy=None, force=False, actor="整理室检索系统"):
    """未裁定行在首次需要正读时由检索系统落定选择；已裁定且胜者不变则不重复记校记。"""
    policy = policy or line["selection_policy"] or DEFAULT_POLICY
    proofs = signed_proofs(conn, line["code"])
    chosen, rule = choose_reading(line, proofs, policy)
    if chosen is None:
        return dict(line), None
    unchanged = (
        line["status"] in ("selected", "succession")
        and line["canonical_source"] == "proof"
        and line["canonical_proof_code"] == chosen["proof_code"]
        and line["selection_policy"] == policy
        and not force
    )
    if unchanged:
        return dict(line), chosen
    seq_detail = {"policy": policy, "rule": rule,
                  "candidates": [{"proof_code": p["proof_code"], "signer": p["signer_name"],
                                  "spelling": p["spelling"]} for p in proofs]}
    conn.execute(
        """UPDATE collation_lines
           SET status='selected', selection_policy=?, selected_by='retrieval-system',
               canonical_source='proof', canonical_proof_code=?,
               canonical_signer_name=?, canonical_spelling=?,
               revision=revision+1, updated_at=CURRENT_TIMESTAMP
           WHERE code=?""",
        (policy, chosen["proof_code"], chosen["signer_name"], chosen["spelling"], line["code"]),
    )
    conn.execute(
        "UPDATE collation_proofs SET ever_adopted=1 WHERE proof_code=?",
        (chosen["proof_code"],),
    )
    refreshed = dict(conn.execute("SELECT * FROM collation_lines WHERE code=?",
                                 (line["code"],)).fetchone())
    add_note(conn, line["code"], "reading_selected", actor=actor, signer=chosen,
             proof_code=chosen["proof_code"], spelling=chosen["spelling"],
             adoption_result="adopted",
             message=f"检索系统按「{policy}」选定 {chosen['signer_name']} 的拼法「{chosen['spelling']}」为正读",
             detail=seq_detail)
    return refreshed, chosen


# ---------------------------------------------------------------------------
# 命令：登记底稿 / 试改还原 / 校样 / 裁定 / 翻校记 / 浏览 / 查词
# ---------------------------------------------------------------------------

def register_line(conn, body, role):
    code = str(pick(body, ("code", "line_code", "line_id", "id", "行码"),
                     default=None) or "").strip()
    line_no = pick(body, ("line_no", "line_number", "original_line_no", "no", "row", "原行号", "行号"),
                   default=None)
    word_id = str(pick(body, ("word_id", "word_number", "word_no", "word", "lemma",
                              "lemma_id", "cid", "词号"), default=None) or "").strip()
    base = clean_spelling(pick(body, ("base_spelling", "base", "base_reading",
                                      "manuscript_spelling", "manuscript_reading",
                                      "original_spelling", "original_reading",
                                      "draft_spelling", "text", "spelling",
                                      "底稿拼法", "原拼"), "clef"))
    modern_raw = pick(body, ("modern_spelling", "modern_reading",
                             "dictionary_spelling", "current_spelling",
                             "modern_form", "现行拼法", "词典拼法"), default=None)
    modern = clean_spelling(modern_raw, "modern_spelling") if modern_raw is not None else ""
    source_ref = str(pick(body, ("source_ref", "source", "ref", "reference", "witness", "出处"),
                          default="") or "")[:200]
    sheet = str(pick(body, ("sheet", "folio", "page", "sheet_no", "册页"), default="") or "")[:200]
    locale = str(pick(body, ("locale", "language", "语言"), default="fr") or "fr")
    if locale not in ("zh", "en", "fr"):
        raise BusinessError("locale 只能是 zh/en/fr", 400, code="invalid_field")
    base_verified = as_flag(pick(body, ("base_verified", "verified", "核读", "已核读"), default=1))

    if line_no is None:
        line_no = int(conn.execute("SELECT COALESCE(MAX(line_no),0)+1 FROM collation_lines").fetchone()[0])
    line_no = as_int(line_no, "line_no")
    if not code:
        code = f"LD-{line_no:03d}"
    if not word_id:
        word_id = f"MOT-{line_no:03d}"
    if conn.execute("SELECT 1 FROM collation_lines WHERE code=?", (code,)).fetchone():
        raise BusinessError(f"勘录行码已存在: {code}", 409, code="duplicate_code")
    if conn.execute("SELECT 1 FROM collation_lines WHERE line_no=?", (line_no,)).fetchone():
        raise BusinessError(f"原行号已登记: {line_no}", 409, code="duplicate_line_no")
    if conn.execute("SELECT 1 FROM collation_lines WHERE word_id=?", (word_id,)).fetchone():
        raise BusinessError(f"词号已绑定其他行: {word_id}", 409, code="duplicate_word")

    conn.execute(
        """INSERT INTO collation_lines
           (code,line_no,word_id,source_ref,sheet,locale,base_spelling,modern_spelling,
            draft_spelling,base_verified,status,canonical_spelling)
           VALUES (?,?,?,?,?,?,?,?,?,?,'registered',?)""",
        (code, line_no, word_id, source_ref, sheet, locale, base, modern, base,
         base_verified, base),
    )
    add_spelling(conn, word_id, code, base, "base")
    add_note(conn, code, "line_registered", actor="整理室原文登记",
             spelling=base, message=f"登记梁端勘录第 {line_no} 行，词号 {word_id}，底稿拼法「{base}」",
             detail={"line_no": line_no, "word_id": word_id, "base_spelling": base,
                     "modern_spelling": modern})
    return dossier_payload(conn, conn.execute(
        "SELECT * FROM collation_lines WHERE code=?", (code,)).fetchone())


def record_trial(conn, body, role):
    line = locate_line(conn, body)
    spelling = clean_spelling(pick(body, ("spelling", "trial_spelling", "try_spelling",
                                          "trial_reading", "试写拼法", "试写", "拼法"),
                                   default=line["modern_spelling"] or line["base_spelling"]),
                              "trial_spelling")
    actor = str(pick(body, ("actor", "editor", "operator", "by", "试校者"), default="试校") or "试校")
    conn.execute(
        "UPDATE collation_lines SET draft_spelling=?, updated_at=CURRENT_TIMESTAMP WHERE code=?",
        (spelling, line["code"]),
    )
    add_spelling(conn, line["word_id"], line["code"], spelling, "trial")
    note = add_note(conn, line["code"], "trial_edit", actor=actor, spelling=spelling,
                    message=f"校者试写拼法「{spelling}」（词号 {line['word_id']} 的试改）",
                    detail={"trial_spelling": spelling, "previous_draft": line["draft_spelling"]})
    refreshed = dict(conn.execute("SELECT * FROM collation_lines WHERE code=?", (line["code"],)).fetchone())
    result = dossier_payload(conn, refreshed)
    result["trial_note"] = note
    return result


def restore_draft(conn, body, role):
    line = locate_line(conn, body)
    target = clean_spelling(pick(body, ("spelling", "restore_spelling", "target_spelling",
                                        "还原拼法"), default=line["base_spelling"]),
                            "restore_spelling")
    changed = line["draft_spelling"] != target
    conn.execute(
        "UPDATE collation_lines SET draft_spelling=?, updated_at=CURRENT_TIMESTAMP WHERE code=?",
        (target, line["code"]),
    )
    add_spelling(conn, line["word_id"], line["code"], target, "base")
    note = None
    if changed or pick(body, ("force_note",), default=False):
        note = add_note(conn, line["code"], "trial_reverted", actor="校者", spelling=target,
                        message=f"试改后照原样抄回底稿拼法「{target}」；词号 {line['word_id']} 的全部拼法别名保留",
                        detail={"restored_spelling": target, "previous_draft": line["draft_spelling"]})
    refreshed = dict(conn.execute("SELECT * FROM collation_lines WHERE code=?", (line["code"],)).fetchone())
    result = dossier_payload(conn, refreshed)
    result["restored"] = True
    result["changed"] = bool(changed)
    if note:
        result["restore_note"] = note
    return result


def submit_proof(conn, body, role):
    line = locate_line(conn, body)
    signer = resolve_signer(conn, body)
    spelling = clean_spelling(pick(body, ("spelling", "reading", "original_spelling",
                                         "proof_spelling", "原拼", "拼法", "校样拼法"),
                                  default=line["base_spelling"]), "spelling")
    kind = str(pick(body, ("reading_kind", "kind", "evidence_type", "stance", "校样类型"),
                    default="other") or "other")
    role_label = signer.get("role_label") or str(
        pick(body, ("role_label", "role", "title", "身份"), default="") or "")
    blob = f"{kind} {role_label} {signer['role_code']} {signer['name']}"
    if any(token in blob for token in ("manuscript", "手稿", "底本", "逐字")):
        kind = "manuscript"
    elif any(token in blob for token in ("modern", "dictionary", "词典", "现行", "今天", "今拼")):
        kind = "modern_dictionary"
    elif kind not in ("manuscript", "modern_dictionary", "other"):
        kind = "other"

    existing = conn.execute(
        "SELECT proof_code FROM collation_proofs WHERE line_code=? AND signer_code=?",
        (line["code"], signer["code"])).fetchone()
    if existing:
        raise BusinessError(f"该校者在本行已有署名校样: {signer['name']}",
                            409, code="duplicate_proof")
    seq = int(conn.execute("SELECT COALESCE(MAX(seq),0)+1 FROM collation_proofs WHERE line_code=?",
                           (line["code"],)).fetchone()[0])
    proof_code = str(pick(body, ("proof_code", "proof_id", "校样号"),
                          default=f"PRF-{line['line_no']:03d}-{seq}") or "").strip()
    if conn.execute("SELECT 1 FROM collation_proofs WHERE proof_code=?", (proof_code,)).fetchone():
        raise BusinessError(f"校样号已存在: {proof_code}", 409, code="duplicate_proof_code")

    signed = as_flag(pick(body, ("signed", "is_signed", "signature_present"), default=1))
    conn.execute(
        """INSERT INTO collation_proofs
           (proof_code,line_code,seq,signer_code,signer_name,role_code,role_label,
            reading_kind,spelling,signed)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (proof_code, line["code"], seq, signer["code"], signer["name"],
         signer["role_code"], role_label, kind, spelling, signed),
    )
    add_spelling(conn, line["word_id"], line["code"], spelling, "proof",
                 proof_code=proof_code, signer_code=signer["code"], created_seq=seq)
    note = add_note(conn, line["code"], "proof_signed", actor=signer["name"], signer=signer,
                    proof_code=proof_code, spelling=spelling,
                    adoption_result="pending",
                    message=f"{role_label or signer['name']} {signer['name']} 提交署名校样，原拼「{spelling}」",
                    detail={"proof_code": proof_code, "reading_kind": kind,
                            "role_label": role_label, "signed": signed})
    refreshed = dict(conn.execute("SELECT * FROM collation_lines WHERE code=?", (line["code"],)).fetchone())
    saved_proof = dict(conn.execute("SELECT * FROM collation_proofs WHERE proof_code=?",
                                     (proof_code,)).fetchone())
    result = dossier_payload(conn, refreshed)
    result["submitted_proof"] = proof_view(refreshed, saved_proof)
    result["proof_note"] = note
    return result


def adjudicate(conn, body, role):
    line = locate_line(conn, body)
    policy = pick(body, ("policy", "selection_policy", "rule", "选读策略"), default=None)
    if policy is not None:
        policy = str(policy)
    force = as_flag(pick(body, ("force", "reselect", "重新裁定"), default=0)) == 1
    refreshed, chosen = materialize_selection(conn, line, policy=policy, force=bool(force))
    return dossier_payload(conn, refreshed)


def dossier(conn, body, role):
    line = locate_line(conn, body)
    if line["status"] == "registered":
        line, _ = materialize_selection(conn, line)
    return dossier_payload(conn, line)


def browse_lines(conn, body, role):
    limit = as_int(pick(body, ("limit", "page_size"), default=100), "limit", maximum=500)
    cursor = pick(body, ("after", "cursor", "after_line_no"), default=None)
    where = []
    params = []
    if cursor is not None:
        where.append("line_no > ?")
        params.append(as_int(cursor, "after"))
    for field, column in (("line_no", "line_no"), ("word_id", "word_id"),
                          ("status", "status"), ("code", "code")):
        value = pick(body, (field,), default=None)
        if value is not None:
            where.append(f"{column}=?")
            params.append(value if column != "line_no" else as_int(value, field))
    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    items = rows(conn, f"SELECT * FROM collation_lines{where_sql} ORDER BY line_no LIMIT ?",
                 (*params, limit + 1))
    next_cursor = items[limit - 1]["line_no"] if len(items) > limit else None
    page = items[:limit]
    counts = {r["line_code"]: r["n"] for r in rows(
        conn, "SELECT line_code, COUNT(*) AS n FROM collation_proofs GROUP BY line_code")}
    signed_counts = {r["line_code"]: r["n"] for r in rows(
        conn, "SELECT line_code, COUNT(*) AS n FROM collation_proofs WHERE signed=1 GROUP BY line_code")}
    result_items = []
    for item in page:
        view = dict(item)
        view["proof_count"] = counts.get(item["code"], 0)
        view["signed_count"] = signed_counts.get(item["code"], 0)
        view["evidence_eligible"] = evidence_eligible(item)
        result_items.append(view)
    return {"items": result_items, "next": next_cursor, "count": len(result_items)}


def _compact_match(conn, line, matched_spellings=None):
    proofs = signed_proofs(conn, line["code"])
    canon = canonical_view(line, proofs)
    if canon["source"] == "proof" and not canon["signer_name"]:
        chosen = next((p for p in proofs if p["proof_code"] == line["canonical_proof_code"]), None)
        if chosen:
            canon["signer_name"] = chosen["signer_name"]
            canon["signer"] = chosen["signer_name"]
            canon["signature"] = chosen["signer_name"]
    eligible = evidence_eligible(line)
    return {
        "word_id": line["word_id"],
        "line_code": line["code"],
        "line_no": line["line_no"],
        "line_number": line["line_no"],
        "canonical_reading": canon,
        "canonical": canon,
        "canonical_spelling": line["canonical_spelling"] or line["base_spelling"],
        "canonical_source": line["canonical_source"],
        "canonical_signer_name": line["canonical_signer_name"],
        "base_spelling": line["base_spelling"],
        "modern_spelling": line["modern_spelling"],
        "status": line["status"],
        "evidence_eligible": eligible,
        "citable": bool(eligible),
        "proof_count": len(proofs),
        "signed_count": sum(1 for p in proofs if p["signed"] == 1),
        "signers": [p["signer_name"] for p in proofs],
        "matched_spellings": matched_spellings or [],
        "source_ref": line["source_ref"],
    }


def search_words(conn, body, role):
    query = pick(body, ("query", "q", "spelling", "text", "term", "word", "keyword",
                        "拼法", "查词"), default=None)
    word_id = pick(body, ("word_id", "word_number", "word_no", "词号"), default=None)
    include_retracted = as_flag(pick(body, ("include_retracted", "all_lines", "include_withdrawn"),
                                     default=0)) == 1
    evidence_only = as_flag(pick(body, ("evidence_only", "citable_only"), default=1)) == 1

    matched_lines = {}
    matched_spellings = {}
    if word_id is not None:
        line = conn.execute("SELECT * FROM collation_lines WHERE word_id=?", (str(word_id),)).fetchone()
        if line:
            matched_lines[line["code"]] = dict(line)
            matched_spellings[line["code"]] = [s["spelling"] for s in rows(
                conn, "SELECT spelling FROM collation_spellings WHERE word_id=? ORDER BY id",
                (line["word_id"],))]
    if query is not None:
        spelling = clean_spelling(query, "query")
        for alias in find_spelling_rows(conn, spelling):
            line_row = conn.execute("SELECT * FROM collation_lines WHERE code=?",
                                     (alias["line_code"],)).fetchone()
            if line_row:
                matched_lines[line_row["code"]] = dict(line_row)
                matched_spellings.setdefault(line_row["code"], [])
                if alias["spelling"] not in matched_spellings[line_row["code"]]:
                    matched_spellings[line_row["code"]].append(alias["spelling"])

    resolved = []
    for code, line in sorted(matched_lines.items(), key=lambda kv: kv[1]["line_no"]):
        if line["status"] == "registered":
            line, _ = materialize_selection(conn, line)
            matched_lines[code] = line
        resolved.append(_compact_match(conn, line, matched_spellings.get(code, [])))
    eligible = [m for m in resolved if m["evidence_eligible"]]
    unevidenced = [m for m in resolved if not m["evidence_eligible"]]
    if include_retracted or not evidence_only:
        matches = resolved
    else:
        matches = eligible

    if not resolved:
        status = "no_word"
    elif eligible:
        status = "matches"
    else:
        status = "no_evidence"
    response = {
        "status": status,
        "query": query if query is not None else word_id,
        "matches": matches,
        "results": matches,
        "evidence_matches": eligible,
        "resolved": resolved,
        "unevidenced": unevidenced,
        "count": len(matches),
        "total_resolved": len(resolved),
    }
    if len(resolved) == 1:
        only = resolved[0]
        response.update({
            "word_id": only["word_id"],
            "line_no": only["line_no"],
            "line_code": only["line_code"],
            "canonical_reading": only["canonical_reading"],
            "canonical_spelling": only["canonical_spelling"],
            "canonical_signer_name": only["canonical_signer_name"],
            "evidence_eligible": only["evidence_eligible"],
            "citable": only["citable"],
        })
    return response


def get_word(conn, body, role):
    word_id = pick(body, ("word_id", "word_number", "word_no", "词号"), default=None)
    query = pick(body, ("query", "spelling", "q", "拼法"), default=None)
    line = None
    if word_id is not None:
        line = conn.execute("SELECT * FROM collation_lines WHERE word_id=?", (str(word_id),)).fetchone()
    if line is None and query is not None:
        for alias in find_spelling_rows(conn, clean_spelling(query, "query")):
            line = conn.execute("SELECT * FROM collation_lines WHERE code=?",
                                (alias["line_code"],)).fetchone()
            if line:
                break
    if line is None:
        raise BusinessError("找不到词号或拼法对应的词", 404, code="unknown_reference")
    line = dict(line)
    if line["status"] == "registered":
        line, _ = materialize_selection(conn, line)
    spellings = rows(conn,
                     "SELECT spelling, folded, provenance, signer_code, proof_code FROM collation_spellings "
                     "WHERE word_id=? ORDER BY id", (line["word_id"],))
    return {
        "word_id": line["word_id"],
        "word_number": line["word_id"],
        "word": dossier_payload(conn, line),
        "line": dossier_payload(conn, line),
        "line_no": line["line_no"],
        "spellings": spellings,
        "aliases": [s["spelling"] for s in spellings],
        "canonical_spelling": line["canonical_spelling"] or line["base_spelling"],
        "evidence_eligible": evidence_eligible(line),
    }


# ---------------------------------------------------------------------------
# 撤签：记录号幂等 + 正读接续 + 双撤回到底稿并撤回核读
# ---------------------------------------------------------------------------

def _withdrawal_outcome(conn, line, transition, record_id, withdrawn_proof, added_notes,
                        *, replayed=False):
    dossier = dossier_payload(conn, line)
    return {
        "status": transition,
        "transition": transition,
        "record_id": record_id,
        "withdrawal_id": record_id,
        "replayed": replayed,
        "line_code": line["code"],
        "line_no": line["line_no"],
        "word_id": line["word_id"],
        "withdrawn_proof": proof_view(line, withdrawn_proof) if withdrawn_proof else None,
        "canonical_reading": dossier["canonical_reading"],
        "canonical_spelling": dossier["canonical_spelling"],
        "canonical_source": dossier["canonical_source"],
        "canonical_signer_name": dossier["canonical_signer_name"],
        "evidence_eligible": dossier["evidence_eligible"],
        "citable": dossier["citable"],
        "withdrawal_count": int(conn.execute(
            "SELECT COUNT(*) FROM collation_withdrawals WHERE line_code=?", (line["code"],)).fetchone()[0]),
        "notes_added": added_notes,
        "collation_notes_added": added_notes,
        "dossier": dossier,
        "collation_dossier": dossier,
    }


def withdraw_signature(conn, body, role):
    line = locate_line(conn, body)
    signer = resolve_signer(conn, body)
    proof_code = pick(body, ("proof_code", "proof_id", "校样号"), default=None)
    if proof_code is not None:
        proof_row = conn.execute("SELECT * FROM collation_proofs WHERE proof_code=?",
                                 (str(proof_code),)).fetchone()
        if proof_row is None or proof_row["line_code"] != line["code"]:
            raise BusinessError("本行没有对应的署名校样", 404, code="unknown_reference")
        proof = dict(proof_row)
    else:
        proof_row = conn.execute(
            "SELECT * FROM collation_proofs WHERE line_code=? AND signer_code=?",
            (line["code"], signer["code"])).fetchone()
        if proof_row is None:
            raise BusinessError(f"{signer['name']} 在本行没有署名校样", 404,
                                code="unknown_reference")
        proof = dict(proof_row)

    record_id = str(pick(body, ("record_id", "withdrawal_id", "withdrawal_code",
                                "withdrawal_record_id", "receipt_id", "record",
                                "撤签记录号", "撤签号"),
                         default=f"AUTO-{proof['proof_code']}"))
    if not 1 <= len(record_id) <= 120:
        raise BusinessError("撤签记录号长度需在 1..120", 400, code="invalid_field")
    digest = digest_body(body)

    # 1) 同一份撤签记录重试：原样回放首次回执，绝不重复记撤签。
    prior = conn.execute("SELECT * FROM collation_withdrawals WHERE record_id=?",
                         (record_id,)).fetchone()
    if prior is not None:
        if prior["request_digest"] != digest or prior["proof_code"] != proof["proof_code"]:
            raise BusinessError("撤签记录号已用于不同的撤签内容", 409,
                                code="withdrawal_record_conflict")
        return json.loads(prior["result_json"])

    # 2) 同一校样已有另一份撤签记录（或签名已撤）：一份署名只能撤一次，
    #    不同记录号的重复撤签按冲突处理；同记录号重试已在上面幂等回放。
    prior_proof = conn.execute("SELECT record_id FROM collation_withdrawals WHERE proof_code=?",
                               (proof["proof_code"],)).fetchone()
    if prior_proof is not None or proof["signed"] == 0:
        raise BusinessError(
            f"该校样署名已由撤签记录 {prior_proof['record_id'] if prior_proof else ''} 撤回",
            409, code="signature_already_withdrawn")

    # 3) 撤签前先让检索系统落定当前正读（种子行早已裁定，这里通常是空操作）。
    line, _ = materialize_selection(conn, line)
    line = dict(line)
    was_canonical = (line["canonical_source"] == "proof"
                     and line["canonical_proof_code"] == proof["proof_code"])
    prior_adoption = proof_adoption(line, proof)

    conn.execute(
        """UPDATE collation_proofs SET signed=0, withdrawal_record_id=?,
           withdrawn_at=CURRENT_TIMESTAMP WHERE proof_code=?""",
        (record_id, proof["proof_code"]),
    )
    proof["signed"] = 0
    proof["withdrawal_record_id"] = record_id
    added = [add_note(
        conn, line["code"], "proof_withdrawn", actor=proof["signer_name"],
        signer={"code": proof["signer_code"], "name": proof["signer_name"]},
        proof_code=proof["proof_code"], spelling=proof["spelling"],
        adoption_result=("adopted_then_withdrawn" if was_canonical
                          else "withdrawn_not_adopted"),
        record_id=record_id,
        message=(f"晚到撤签记录 {record_id}：正读校者 {proof['signer_name']} 撤回署名"
                 f"（原拼「{proof['spelling']}」，此前采用结果：{prior_adoption}）"
                 if was_canonical else
                 f"晚到撤签记录 {record_id}：校者 {proof['signer_name']} 撤回署名"
                 f"（原拼「{proof['spelling']}」，该份校样此前未被采用）"),
        detail={"record_id": record_id, "was_canonical": was_canonical,
                "prior_adoption_result": prior_adoption,
                "request_digest": digest},
    )]

    remaining = signed_proofs(conn, line["code"], only_signed=True)
    if was_canonical and remaining:
        nxt, rule = choose_reading(line, remaining, line["selection_policy"] or DEFAULT_POLICY)
        conn.execute(
            """UPDATE collation_lines
               SET status='succession', canonical_source='proof', canonical_proof_code=?,
                   canonical_signer_name=?, canonical_spelling=?,
                   revision=revision+1, updated_at=CURRENT_TIMESTAMP
               WHERE code=?""",
            (nxt["proof_code"], nxt["signer_name"], nxt["spelling"], line["code"]),
        )
        conn.execute("UPDATE collation_proofs SET ever_adopted=1 WHERE proof_code=?",
                     (nxt["proof_code"],))
        added.append(add_note(
            conn, line["code"], "reading_succeeded", actor="整理室检索系统", signer=nxt,
            proof_code=nxt["proof_code"], spelling=nxt["spelling"],
            adoption_result="adopted", record_id=record_id,
            message=f"原正读 {proof['signer_name']} 撤签后，另一份仍有签名的校样"
                    f"（{nxt['signer_name']}「{nxt['spelling']}」）接作正读",
            detail={"successor_proof_code": nxt["proof_code"], "successor_signer": nxt["signer_name"],
                    "policy": line["selection_policy"] or DEFAULT_POLICY, "rule": rule,
                    "trigger_record_id": record_id}))
        transition = "canonical_succession"
        refreshed = dict(conn.execute("SELECT * FROM collation_lines WHERE code=?",
                                      (line["code"],)).fetchone())
    elif was_canonical and not remaining:
        conn.execute(
            """UPDATE collation_lines
               SET status='retracted', base_verified=0, canonical_source='base',
                   canonical_proof_code='', canonical_signer_name='',
                   canonical_spelling=base_spelling,
                   revision=revision+1, updated_at=CURRENT_TIMESTAMP
               WHERE code=?""",
            (line["code"],),
        )
        added.append(add_note(
            conn, line["code"], "base_reading_restored", actor="整理室检索系统",
            spelling=line["base_spelling"], adoption_result="base_fallback",
            record_id=record_id,
            message=f"两份校样均已撤签，正读回到核读过的底稿拼法「{line['base_spelling']}」",
            detail={"restored_base_spelling": line["base_spelling"],
                    "trigger_record_id": record_id}))
        added.append(add_note(
            conn, line["code"], "original_verification_withdrawn", actor="整理室",
            record_id=record_id,
            message="原文核读随双签撤回一并撤回，本行不再作为查词凭据",
            detail={"evidence_eligible": False, "trigger_record_id": record_id}))
        transition = "base_fallback_retracted"
        refreshed = dict(conn.execute("SELECT * FROM collation_lines WHERE code=?",
                                      (line["code"],)).fetchone())
    else:
        conn.execute(
            "UPDATE collation_lines SET revision=revision+1, updated_at=CURRENT_TIMESTAMP WHERE code=?",
            (line["code"],),
        )
        transition = "canonical_unchanged"
        refreshed = dict(conn.execute("SELECT * FROM collation_lines WHERE code=?",
                                      (line["code"],)).fetchone())

    outcome = _withdrawal_outcome(conn, refreshed, transition, record_id, proof, added)
    conn.execute(
        "INSERT INTO collation_withdrawals(record_id,line_code,proof_code,signer_code,"
        "request_digest,result_json) VALUES (?,?,?,?,?,?)",
        (record_id, line["code"], proof["proof_code"], proof["signer_code"],
         digest, _json(outcome)),
    )
    return outcome


# ---------------------------------------------------------------------------
# 64 行梁端勘录目录：逐行试改再还原、收齐两份校样、检索系统定正读
# ---------------------------------------------------------------------------

def seed_catalog(conn):
    """幂等装入梁端勘录 64 行完整流程；第二次运行不重复、不覆盖在线状态。"""
    ensure_seed_signers(conn)
    existing = conn.execute("SELECT value FROM service_metadata WHERE name='collation_catalog_v1'").fetchone()
    line_count = int(conn.execute("SELECT COUNT(*) FROM collation_lines").fetchone()[0])
    if existing is not None or line_count >= CATALOG_SIZE:
        return {"collation_lines": line_count,
                "collation_proofs": int(conn.execute(
                    "SELECT COUNT(*) FROM collation_proofs").fetchone()[0]),
                "collation_notes": int(conn.execute(
                    "SELECT COUNT(*) FROM collation_notes").fetchone()[0]),
                "seeded": False}

    for index, (old, modern, gloss) in enumerate(CATALOG_PAIRS, start=1):
        code = f"LD-{index:03d}"
        word_id = f"MOT-{index:03d}"
        register_line(conn, {
            "code": code, "line_no": index, "word_id": word_id,
            "base_spelling": old, "modern_spelling": modern,
            "source_ref": f"梁端勘录·梁端册 第{index}行",
            "sheet": f"LD-T-{index:02d}", "locale": "fr",
            "gloss": gloss,
        }, "admin")
        # 逐行试改：校者把底稿旧拼试写成现行拼法……
        record_trial(conn, {
            "line_code": code, "spelling": modern, "actor": "试校",
            "note": f"{gloss}试写",
        }, "admin")
        # ……随后照原样抄回底稿。
        restore_draft(conn, {"line_code": code}, "admin")
        # 甲：手稿编目员逐字对底本，照录手稿旧拼。
        submit_proof(conn, {
            "line_code": code, "proof_code": f"PRF-{index:03d}-JIA",
            "signer_code": "SIGN-JIA", "signer_name": "甲",
            "role_code": "manuscript_cataloger", "role_label": "手稿编目员",
            "reading_kind": "manuscript", "spelling": old,
        }, "admin")
        # 乙：法文编辑拿今天的拼法校稿，照现行词典写今拼。
        submit_proof(conn, {
            "line_code": code, "proof_code": f"PRF-{index:03d}-YI",
            "signer_code": "SIGN-YI", "signer_name": "乙",
            "role_code": "french_editor", "role_label": "法文编辑",
            "reading_kind": "modern_dictionary", "spelling": modern,
        }, "admin")
        # 编修收齐校样，正读由整理室检索系统按固定规则选定。
        adjudicate(conn, {"line_code": code, "policy": DEFAULT_POLICY}, "admin")

    conn.execute("INSERT INTO service_metadata(name,value) VALUES ('collation_catalog_v1','ready')")
    return {
        "collation_lines": CATALOG_SIZE,
        "collation_words": CATALOG_SIZE,
        "collation_proofs": CATALOG_SIZE * 2,
        "collation_spellings": int(conn.execute(
            "SELECT COUNT(*) FROM collation_spellings").fetchone()[0]),
        "collation_notes": int(conn.execute("SELECT COUNT(*) FROM collation_notes").fetchone()[0]),
        "seeded": True,
    }


def install_catalog(conn, body, role):
    result = seed_catalog(conn)
    return {"status": "catalog_ready", **result}


# ---------------------------------------------------------------------------
# 命令路由（供 runtime.dispatch / domain.commands 注册，含常见别名与中文命令）
# ---------------------------------------------------------------------------

OPERATION_ROUTES = {
    # 原文登记与试改还原
    "register-collation-line": (register_line, TEAM_ROLES),
    "register-liangduan-line": (register_line, TEAM_ROLES),
    "register-kanlu-line": (register_line, TEAM_ROLES),
    "create-collation-line": (register_line, TEAM_ROLES),
    "register-original-text-line": (register_line, TEAM_ROLES),
    "登记勘录行": (register_line, TEAM_ROLES),
    # 试改与还原
    "record-collation-trial": (record_trial, TEAM_ROLES),
    "trial-edit-collation-line": (record_trial, TEAM_ROLES),
    "trial-edit-liangduan-line": (record_trial, TEAM_ROLES),
    "record-trial-spelling": (record_trial, TEAM_ROLES),
    "try-collation-spelling": (record_trial, TEAM_ROLES),
    "试改拼法": (record_trial, TEAM_ROLES),
    "restore-collation-line": (restore_draft, TEAM_ROLES),
    "restore-collation-draft": (restore_draft, TEAM_ROLES),
    "revert-collation-trial": (restore_draft, TEAM_ROLES),
    "restore-trial-spelling": (restore_draft, TEAM_ROLES),
    "restore-draft-spelling": (restore_draft, TEAM_ROLES),
    "还原底稿": (restore_draft, TEAM_ROLES),
    # 署名校样
    "submit-collation-proof": (submit_proof, TEAM_ROLES),
    "register-collation-proof": (submit_proof, TEAM_ROLES),
    "sign-collation-proof": (submit_proof, TEAM_ROLES),
    "add-collation-proof": (submit_proof, TEAM_ROLES),
    "submit-liangduan-proof": (submit_proof, TEAM_ROLES),
    "register-proof-sheet": (submit_proof, TEAM_ROLES),
    "提交校样": (submit_proof, TEAM_ROLES),
    # 检索系统定正读
    "adjudicate-collation-line": (adjudicate, TEAM_ROLES),
    "select-canonical-reading": (adjudicate, TEAM_ROLES),
    "settle-collation-line": (adjudicate, TEAM_ROLES),
    "decide-canonical-reading": (adjudicate, TEAM_ROLES),
    "finalize-collation": (adjudicate, TEAM_ROLES),
    "定正读": (adjudicate, TEAM_ROLES),
    # 按原行号翻校记 / 看本行全档
    "get-collation-dossier": (dossier, READ_ROLES),
    "get-collation-line": (dossier, READ_ROLES),
    "collation-line": (dossier, READ_ROLES),
    "get-collation-notes": (dossier, READ_ROLES),
    "collation-notes": (dossier, READ_ROLES),
    "browse-collation-notes": (dossier, READ_ROLES),
    "flip-collation-notes": (dossier, READ_ROLES),
    "show-collation-line": (dossier, READ_ROLES),
    "get-line-collation": (dossier, READ_ROLES),
    "get-liangduan-line": (dossier, READ_ROLES),
    "liangduan-notes": (dossier, READ_ROLES),
    "翻校记": (dossier, READ_ROLES),
    # 浏览行
    "browse-collation-lines": (browse_lines, READ_ROLES),
    "list-collation-lines": (browse_lines, READ_ROLES),
    "browse-liangduan-lines": (browse_lines, READ_ROLES),
    "浏览勘录行": (browse_lines, READ_ROLES),
    # 任一拼法查词号
    "search-collation-words": (search_words, READ_ROLES),
    "lookup-collation-word": (search_words, READ_ROLES),
    "find-collation-word": (search_words, READ_ROLES),
    "query-collation-word": (search_words, READ_ROLES),
    "search-collation-readings": (search_words, READ_ROLES),
    "search-collation-spellings": (search_words, READ_ROLES),
    "search-liangduan-words": (search_words, READ_ROLES),
    "lookup-liangduan-word": (search_words, READ_ROLES),
    "查词": (search_words, READ_ROLES),
    # 词号原始解析（含已撤回凭据的行）
    "get-collation-word": (get_word, READ_ROLES),
    "resolve-collation-word": (get_word, READ_ROLES),
    "collation-word": (get_word, READ_ROLES),
    "词号检索": (get_word, READ_ROLES),
    # 撤签（记录号幂等）
    "withdraw-collation-proof": (withdraw_signature, ADMIN_ROLES),
    "withdraw-signature": (withdraw_signature, ADMIN_ROLES),
    "retract-collation-proof": (withdraw_signature, ADMIN_ROLES),
    "withdraw-proof": (withdraw_signature, ADMIN_ROLES),
    "submit-signature-withdrawal": (withdraw_signature, ADMIN_ROLES),
    "record-collation-withdrawal": (withdraw_signature, ADMIN_ROLES),
    "withdraw-liangduan-signature": (withdraw_signature, ADMIN_ROLES),
    "撤签": (withdraw_signature, ADMIN_ROLES),
    # 目录安装
    "install-collation-catalog": (install_catalog, TEAM_ROLES),
    "seed-collation-catalog": (install_catalog, TEAM_ROLES),
    "seed-liangduan": (install_catalog, TEAM_ROLES),
    "装入梁端目录": (install_catalog, TEAM_ROLES),
}


# ---------------------------------------------------------------------------
# 直接调用的门面（便于测试与脚本不经过 dispatch）
# ---------------------------------------------------------------------------

class CollationRoom:
    """以文件 SQLite 为底的梁端勘录房间；每个方法在独立事务中执行。"""

    def __init__(self, path=None):
        self.path = str(path) if path is not None else None

    def _run(self, handler, body=None, role="admin"):
        with storage.transaction(self.path) as conn:
            return handler(conn, body or {}, role)

    def seed(self):
        return self._run(seed_catalog)

    def register_line(self, **body):
        return self._run(register_line, body)

    def record_trial(self, **body):
        return self._run(record_trial, body)

    def restore_draft(self, **body):
        return self._run(restore_draft, body)

    def submit_proof(self, **body):
        return self._run(submit_proof, body)

    def adjudicate(self, **body):
        return self._run(adjudicate, body)

    def dossier(self, **body):
        return self._run(dossier, body, "viewer")

    def browse_lines(self, **body):
        return self._run(browse_lines, body, "viewer")

    def search(self, **body):
        return self._run(search_words, body, "viewer")

    def get_word(self, **body):
        return self._run(get_word, body, "viewer")

    def withdraw_signature(self, **body):
        return self._run(withdraw_signature, body, "admin")


# 兼容不同命名习惯的别名。
LiangduanRoom = CollationRoom
CollationRegistry = CollationRoom
CollationService = CollationRoom
LiangduanCollation = CollationRoom
LiangduanRegistry = CollationRoom


# ---------------------------------------------------------------------------
# 端到端复盘与命令行
# ---------------------------------------------------------------------------

def demo_report(database=None):
    """走真实 dispatch 复现 64 行性能与撤签全流程，返回复盘报告。"""
    from runtime import dispatch
    from domain.seed import seed as domain_seed

    temporary = None
    if database is None:
        temporary = tempfile.TemporaryDirectory(prefix="liangduan-demo-")
        database = str(Path(temporary.name) / "liangduan.sqlite3")
    try:
        with storage.transaction(database) as conn:
            seeded = domain_seed(conn)

        timings_ms = []
        dossiers = []
        for index in range(1, CATALOG_SIZE + 1):
            started = time.perf_counter()
            record = dispatch.invoke("get-collation-dossier", {"line_no": index},
                                     "admin", database)
            timings_ms.append((time.perf_counter() - started) * 1000.0)
            dossiers.append(record)
            assert record["word_id"] == f"MOT-{index:03d}", index
            assert len(record["proofs"]) == 2, index
            assert {p["signer_name"] for p in record["proofs"]} == {"甲", "乙"}, index
        under_12 = sum(1 for elapsed in timings_ms if elapsed < 12.0)

        search_clef = dispatch.invoke("search-collation-words", {"query": "clef"},
                                      "viewer", database)
        search_cle_accent = dispatch.invoke("search-collation-words", {"query": "clé"},
                                            "viewer", database)
        assert search_clef["word_id"] == "MOT-001"
        assert search_cle_accent["word_id"] == "MOT-001"
        assert search_clef["canonical_spelling"] == search_cle_accent["canonical_spelling"] == "clef"

        before = dispatch.invoke("get-collation-dossier", {"line_no": 1}, "admin", database)
        notes_before = len(before["notes"])
        w1_body = {"line_no": 1, "signer": "甲", "record_id": "WD-DEMO-LD001-JIA"}
        w1 = dispatch.invoke("withdraw-collation-proof", w1_body, "admin", database)
        w1_retry = dispatch.invoke("withdraw-collation-proof", dict(w1_body), "admin", database)
        notes_after_w1 = dispatch.invoke("get-collation-dossier", {"line_no": 1},
                                         "admin", database)
        assert w1_retry == w1, "同一撤签记录重试必须回放同一回执"
        assert len(notes_after_w1["notes"]) == notes_before + 2, \
            "正读撤签应只新增撤签与接续两条校记"
        assert w1["canonical_spelling"] == "clé"
        assert w1["canonical_signer_name"] == "乙"

        w2_body = {"line_no": 1, "signer": "乙", "record_id": "WD-DEMO-LD001-YI"}
        w2 = dispatch.invoke("withdraw-collation-proof", w2_body, "admin", database)
        final = dispatch.invoke("get-collation-dossier", {"line_no": 1}, "admin", database)
        search_retracted = dispatch.invoke("search-collation-words", {"query": "clef"},
                                           "viewer", database)
        word_still_resolves = dispatch.invoke("get-collation-word", {"query": "clé"},
                                              "viewer", database)
        assert w2["status"] == "base_fallback_retracted"
        assert final["canonical_spelling"] == "clef"
        assert final["evidence_eligible"] == 0
        assert search_retracted["matches"] == []
        assert search_retracted["status"] == "no_evidence"
        assert word_still_resolves["word_id"] == "MOT-001"

        ordered = sorted(timings_ms)
        return {
            "seed": seeded,
            "performance": {
                "calls": CATALOG_SIZE,
                "under_12ms": under_12,
                "threshold_required": 61,
                "min_ms": round(min(timings_ms), 4),
                "median_ms": round(ordered[len(ordered) // 2], 4),
                "max_ms": round(max(timings_ms), 4),
                "timings_ms": [round(value, 4) for value in timings_ms],
            },
            "line1": {
                "initial_canonical": before["canonical_reading"],
                "after_jia_withdrawal": {"status": w1["status"],
                                         "canonical_spelling": w1["canonical_spelling"],
                                         "canonical_signer_name": w1["canonical_signer_name"]},
                "retry_identical": w1_retry == w1,
                "after_yi_withdrawal": {"status": w2["status"],
                                        "canonical_spelling": final["canonical_spelling"],
                                        "evidence_eligible": final["evidence_eligible"]},
                "search_after_retraction_status": search_retracted["status"],
                "word_still_resolves": word_still_resolves["word_id"],
                "note_kinds": [n["kind"] for n in final["notes"]],
                "proofs": [{"signer": p["signer_name"], "spelling": p["original_spelling"],
                            "adoption_result": p["adoption_result"]} for p in final["proofs"]],
            },
            "checks_passed": True,
        }
    finally:
        if temporary is not None:
            temporary.cleanup()


def main(argv=None):
    parser = argparse.ArgumentParser(description="梁端勘录原文登记校勘子系统")
    parser.add_argument("--database", help="SQLite 数据库路径（全局）")
    sub = parser.add_subparsers(dest="action", required=True)
    demo_parser = sub.add_parser("demo", help="在临时库或指定库复现完整流程与 64 行性能")
    demo_parser.add_argument("--database", help="SQLite 数据库路径")
    seed_parser = sub.add_parser("seed", help="幂等装入 64 行梁端目录")
    seed_parser.add_argument("--database", help="SQLite 数据库路径（覆盖全局参数）")
    args = parser.parse_args(argv)
    database = getattr(args, "database", None)
    if args.action == "seed":
        path = getattr(args, "database", None) or database
        with storage.transaction(path) as conn:
            outcome = seed_catalog(conn)
        print(json.dumps({"status": "seeded", "result": outcome}, ensure_ascii=False,
                         sort_keys=True, indent=2))
        return 0
    path = getattr(args, "database", None) or database
    report = demo_report(path)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
