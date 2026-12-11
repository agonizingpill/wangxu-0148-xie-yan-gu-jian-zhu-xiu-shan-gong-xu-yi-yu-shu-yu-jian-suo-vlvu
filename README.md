# 楔言 · 古建筑修缮工序异语术语检索

虚构的阜梁古屋资料整理室编制古建筑木构的双语调查报告。三位编辑分别看构件勘录、图号和异语工序描述，同名的结构记录和表层描述曾被相互误译。楔言仅整理文献语义、整理按部位和工序限定的跨语词句与出处，提供资料编辑引用依据。

查询围绕古建筑调查报告工序译名，交付携带构件部位及原文依据的修缮术语查询结果。相同译名不得跨修缮工序对齐，放弃施工来源使译名进入待证。

## 启动和复盘

需要 Python 3.11.2。以下命令在仓库根目录运行。

```sh
python3 -m app seed
python3 -m app demo
python3 -m app call compatible-survey-context --role viewer --body '{"code":"CTX-17","part":"lintel","phase":"recording"}'
python3 -m unittest
docker compose up -d --build --wait
curl http://127.0.0.1:19907/health
```

服务 HTTP 的 `POST /session` 接受 `role` 和 `password` 并发放短期令牌。以 `Authorization: Bearer` 提交到 `POST /commands/<命令>`。`GET /commands` 列出当前权限范围。演示账号为 `admin`、`operator`、`viewer`，默认密码分别为 `admin-demo`、`operator-demo`、`viewer-demo`。

## 业务命令

| 模块 | 命令 | 用途 |
|---|---|---|
| 调查部位和工序 | `compatible-survey-context` | 按部位和实际工序选择报告语境，不用同建筑名代替语境。 |
| 调查报告原文行 | `check-survey-line` | 只有在当前语境和已核读状态的原文行才能支持译名。 |
| 异语词义标记 | `search-repair-senses` | 语境优先筛词义，再用重音折叠和词元覆盖查同语、跨语候选。 |
| 双语编辑裁决 | `check-rendering-decision` | 跨语裁决必须共享词义与部位工序，双边来源仍然可以引用。 |
| 异语调查公报引用 | `resolve-report-citation` | 根据文献语境查词义后核对双语裁定，给编辑已核证译名和报告出处。 |

在线算法采用部位工序语境加权词元对齐和译义证据裁决。有效记录、修订证据和操作回执经 SQLite WAL 持久化；命令执行和审计提交在同一事务。接口可用相应 `get-*`、`browse-*` 和 `revisions-*` 命令复核旧值与修订来源。

`fixtures/day.json` 包含虚构业务样例、操作和预期响应。第二次运行 `seed` 保留在线修订。`demo` 使用独立临时数据库并逐步输出 JSON。

## 梁端勘录校勘子系统

同一整理室的“梁端勘录原文登记”另设 64 行法文底稿（首行即手稿旧拼 `clef` 与现行词典拼 `clé`），每行一个词号，逐行完成试改再还原，并收齐甲（手稿编目员照录 `clef`）、乙（法文编辑照今拼 `clé`）两份署名校样。整理室检索系统按固定规则定一份正读；任一种拼法都查回同一词号与同一正读，按原行号翻校记可见两人的署名、原拼与采用结果。晚到撤签按撤签记录号幂等：正读校者撤签而另一份仍签名时由其接作正读且校记保留“曾采用后撤签”；同一份撤签重试不重复记撤签；两人都撤签则回到核读底稿拼法并撤回原文核读，该行不再作为查词凭据。

```sh
python3 -m app collate          # 复现 64 行性能口径与撤签接续/双撤全流程
python3 -m unittest tests.test_collation_room -v
```

命令、表结构与状态机见 [docs/collation.md](docs/collation.md)（`domain/collation.py`，别名入口 `domain/liangduan.py`，迁移 `domain/migrations/05_collation.sql`）。

容器包含 API、HTTP 网关、后台检查、SQLite 一致性备份与审计处理。默认数据库为 `data/service.sqlite3`。本地操作与容器的配置方法见 [运行手册](docs/operating.md)。项目采用 [MIT License](LICENSE)。
