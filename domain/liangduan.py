"""梁端勘录子系统的别名入口。

实现位于 :mod:`domain.collation`；本模块把任务叙事中的“梁端勘录”命名映射到同一套
登记、校样、正读、校记与撤签能力，方便按梁端命名直接导入或编写复盘脚本。
"""
from domain.collation import (  # noqa: F401
    ADMIN_ROLES,
    CATALOG_PAIRS,
    CATALOG_SIZE,
    DEFAULT_POLICY,
    POLICY_EARLIEST,
    POLICY_MANUSCRIPT_FIRST,
    POLICY_MODERN_FIRST,
    READ_ROLES,
    TEAM_ROLES,
    CollationRoom,
    CollationRegistry,
    CollationService,
    LiangduanCollation,
    LiangduanRegistry,
    LiangduanRoom,
    OPERATION_ROUTES,
    choose_reading,
    demo_report,
    dossier_payload,
    fold_spelling,
    get_word,
    install_catalog,
    materialize_selection,
    register_line,
    record_trial,
    resolve_signer,
    restore_draft,
    search_words,
    seed_catalog,
    submit_proof,
    withdraw_signature,
)

# 语义化别名：编修在原文登记里收齐校样、定正读、翻校记、办撤签。
LiangduanRegistryRoom = CollationRoom
KanluRegistry = CollationRoom
JiaoyiRegistry = CollationRoom


def build_catalog():
    """返回 64 行梁端底稿数据（旧拼、今拼、词义注）。"""
    return [
        {"line_no": index, "code": f"LD-{index:03d}", "word_id": f"MOT-{index:03d}",
         "base_spelling": old, "modern_spelling": modern, "gloss": gloss}
        for index, (old, modern, gloss) in enumerate(CATALOG_PAIRS, start=1)
    ]


def main(argv=None):
    from domain.collation import main as _main
    return _main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
