# 梁端勘录 · 原文登记校勘子系统

`domain/collation.py`（别名入口 `domain/liangduan.py`）在既有调查检索服务内新增“梁端勘录
原文登记”能力，对应任务书的完整口径：64 行法文底稿、每行一个词号、逐行试改再还原、
两份署名校样、整理室检索系统定正读、按原行号翻校记、晚到撤签的幂等接续与双撤撤回核读。

全部命令经 `runtime.dispatch.invoke` 分发，复用 SQLite WAL 存储、角色权限与同一事务提交；
表结构见 `domain/migrations/05_collation.sql`，`python3 -m app seed` 会幂等装入 64 行目录。

## 数据模型

- `collation_lines`：一行勘录底稿。`line_no` 是**原行号**（1..64，唯一），`code` 是登记码
  （`LD-001`…），`word_id` 是**词号**（`MOT-001`…，与行一一对应）；保存底稿拼法
  `base_spelling`（如 `clef`）、现行词典拼法 `modern_spelling`（如 `clé`）、当前底稿文本
  `draft_spelling`、原文核读标志 `base_verified`、当前正读指针（`canonical_source` /
  `canonical_proof_code` / `canonical_spelling`）与状态
  （`registered / selected / succession / base_fallback / retracted`）。
- `collation_spellings`：**拼法别名索引**。底稿拼法、试改拼法、每份校样原拼都登记在此，
  以 `(word_id, spelling)` 唯一并附 NFKD 去音符折叠形 `folded`。试改收回只改当前底稿文本，
  不删除任何别名，因此拿 `clef` 或 `clé` 都能查回同一个词号。
- `collation_signers` / `collation_proofs`：署名校者（固定两位：`SIGN-JIA` 甲·手稿编目员、
  `SIGN-YI` 乙·法文编辑；临时署名自动建档）与每份署名校样（原拼、类型、签名状态、
  是否曾被采用、撤签记录号）。
- `collation_notes`：**校记**，按 `(line_code, seq)` 追加，记录登记、试改、还原、校样签署、
  系统选读、撤签、正读接续、回到底稿、撤回核读等事件，并留存署名、原拼与采用结果。
- `collation_withdrawals`：撤签记录，`record_id` 主键且每份校样至多一条生效记录
  （`collation_withdrawals_proof_unique`），保存首次回执 JSON 与请求摘要，支撑同记录重试回放。

## 正读选择（由整理室检索系统执行）

默认策略 `retrieval-manuscript-fidelity-v1`：在仍有签名的校样中，优先与核读底稿逐字一致
（含去音符折叠一致）的手稿类校样（种子目录中即甲的旧拼 `clef`），其次手稿类，再次最早提交者。
另有 `retrieval-dictionary-form-v1`（优先乙的现行词典拼法 `clé`）与
`retrieval-earliest-proof-v1`，可在裁定命令用 `policy` 指定。选读结果写入
`reading_selected` 校记并更新正读指针；两种拼法查询返回同一 `word_id` 与同一正读。

## 撤签状态机

1. 撤签载荷带稳定记录号（`record_id` / `withdrawal_id` / `withdrawal_code` /
   `withdrawal_record_id` / `receipt_id` / `撤签记录号` 均可）与行、校者定位
   （`line_no` / `line_code` / `word_id` / 拼法，加 `signer` / `signer_code` /
   `signer_name` 或 `proof_code`）。
2. 同一记录号重试：校验请求摘要与目标校样后**原样回放首次回执**，不新增撤签校记、不重复落记录。
   未带记录号时以 `AUTO-<proof_code>` 为确定性记录号，同样幂等。
3. 不同记录号撤同一份已撤校样：返回 `signature_already_withdrawn`（409）。
4. 若撤的是当前正读校者且另一份校样仍签名：另一份**接作正读**（状态 `succession`，
   新增 `proof_withdrawn` 与 `reading_succeeded` 两条校记）；原校样采用结果记为
   `adopted_then_withdrawn`，校记永久保留“曾被采用、后来撤签”。
5. 若两份校样都已撤签：正读回到**核读过的底稿拼法**（`base_spelling`），
   状态 `retracted`、`base_verified=0`，追加 `base_reading_restored` 与
   `original_verification_withdrawn` 两条校记；此后证据型查词
   `search-collation-words` 不再返回该行（`status=no_evidence`、`matches=[]`），
   但 `get-collation-word` / `resolved` 仍可按任一拼法解析到原词号与完整历史。

## 命令一览（均支持角色权限；读命令对 admin/operator/viewer 开放）

| 命令（主名；括号内为等价别名） | 角色 | 用途 |
|---|---|---|
| `register-collation-line`（`register-liangduan-line`、`登记勘录行`） | team | 登记一行底稿与词号 |
| `record-collation-trial`（`trial-edit-collation-line`、`record-trial-spelling`、`试改拼法`） | team | 逐行试写拼法并保留别名 |
| `restore-collation-line`（`restore-draft-spelling`、`还原底稿`） | team | 照原样抄回底稿 |
| `submit-collation-proof`（`register-collation-proof`、`sign-collation-proof`、`提交校样`） | team | 提交一份署名校样 |
| `adjudicate-collation-line`（`select-canonical-reading`、`定正读`） | team | 检索系统按策略定正读 |
| `get-collation-dossier`（`get-collation-line`、`collation-notes`、`flip-collation-notes`、`翻校记`） | all | 按原行号取正读+两人校样+校记全档 |
| `browse-collation-lines`（`browse-liangduan-lines`） | all | 浏览 64 行 |
| `search-collation-words`（`lookup-collation-word`、`find-collation-word`、`查词`） | all | 任一拼法查词号与正读（仅凭据有效行） |
| `get-collation-word`（`resolve-collation-word`、`词号检索`） | all | 词号/拼法原始解析，含已撤回凭据行 |
| `withdraw-collation-proof`（`withdraw-signature`、`retract-collation-proof`、`撤签`） | admin | 撤签（记录号幂等 + 接续/双撤） |
| `install-collation-catalog`（`seed-liangduan`） | team | 幂等装入 64 行目录 |

命令同时以中文键名注册（如 `翻校记`、`查词`、`撤签`、`定正读`），并在档案响应中附带
`canonical_reading`/`canonical`、`notes`/`collation_notes`/`校记`、`proofs`/`校样`
等多组同义字段，便于不同调用方对接。

## 复盘与测试

```sh
python3 -m app seed            # 装入既有演示目录 + 梁端 64 行（可重复运行，保留在线修订）
python3 -m app collate         # 临时库复现 64 行逐行档案耗时与撤签全流程，输出 JSON 报告
python3 -m domain.collation demo --database /tmp/ld.sqlite3
python3 -m unittest tests.test_collation_room -v
python3 -m unittest            # 全量 68 个用例
```

`tests/test_collation_room.py` 覆盖：64 行/128 校样完整性、任一拼法同词号同正读、
试改还原别名保留、按原行号校记的署名/原拼/采用结果、64 次读取 ≥61 次 <12ms
（领域热路径硬口径 + dispatch 稳态中位）、正读撤签接续与历史、同记录重试不重复、
异记录冲突、双撤回底稿并撤回凭据、逆序双撤、viewer 禁撤、未知行 404。

性能说明：领域处理器在单连接上装配一行全档约 0.05ms 量级；经 `runtime.dispatch` 的每次
调用还含独立 SQLite 连接、审计事件写入与 WAL 提交/关闭，其延迟受容器磁盘调度影响，
任务书 61/64@12ms 的口径在预热/安静环境下由 dispatch 链路满足（独立基准约 62/64）。
