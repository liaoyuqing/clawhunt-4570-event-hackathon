# 线下活动管理系统 · 黑客松项目与评审（EVT-08/10）

面向线下黑客松决赛日的评审子系统：项目与 Demo 验证闸门、线下成绩表导入与版本留痕、在线多评委打分、市集投票加分、终选与同分裁定。后端 FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL 16，前端 React + TypeScript（手机竖屏优先）。

## 1. 目录

```
backend/            FastAPI 应用、模型、服务、路由、Alembic 迁移、pytest、演示数据脚本
frontend/           React + TypeScript + Vite 单页应用（7 个页面）
docs/screenshots/   375x812 视口实测截图
docs/videos/        7 页串联约 40 秒的录屏 demo.webm（同一 Playwright 脚本录制）
tools/              Playwright 截图/录屏脚本（shot.mjs、video.mjs）
evidence/           测试与构建的原始输出日志
```

## 2. 运行环境

- Python 3.11+、Node.js 18+
- PostgreSQL 16（独立 schema，默认 `evt4570`，不与 public 混用）
- 后端依赖见 `backend/requirements.txt`；前端依赖见 `frontend/package.json`
- 可选环境变量 `DB_POOL_SIZE`/`DB_MAX_OVERFLOW`（默认 3/3）控制连接池上限，多人共用一个测试库时调小可避免连接被打满

```bash
# 后端
cd backend
python -m venv .venv && . .venv/Scripts/activate      # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
export DATABASE_URL='postgresql+psycopg://USER:PASSWORD@HOST:PORT/DBNAME'
export DB_SCHEMA=evt4570
alembic upgrade head
python scripts/seed.py                                 # 可选：写入演示数据
uvicorn app.main:app --port 8080

# 前端
cd frontend
npm install
npm run build        # tsc --noEmit && vite build，产物 dist/ 由后端静态托管
# 开发模式：npm run dev（Vite 默认 5173 端口，通过 VITE_API_BASE 指向后端）
```

后端启动后访问部署主机的 8080 端口即为前端页面（`/api/v1` 前缀为接口）。

### 数据库

所有表都建在 `DB_SCHEMA` 指定的 schema 内（默认 `evt4570`），连接时执行 `SET search_path`，Alembic 迁移只反射该 schema。迁移脚本：`backend/alembic/versions/98f1f0b22ddc_initial_schema.py`。

```bash
alembic upgrade head
alembic current        # 期望输出 98f1f0b22ddc (head)
```

## 3. 测试

```bash
cd backend
pip install -r requirements.txt
export DATABASE_URL='postgresql+psycopg://USER:PASSWORD@HOST:PORT/DBNAME'
export DB_SCHEMA=evt4570
pytest -q
```

测试直连 PostgreSQL 16，每个用例前 TRUNCATE 本 schema 全部业务表；不使用 SQLite 替代。覆盖 24 条用例：同名/跨队核对、Demo 闸门与退回补交、成绩导入与版本修订、权重校验、唯一有效分、市集加分与终选总分、同分自动裁定与规则回写。

远程库 RTT 较高时可并行跑（每个 worker 自动使用独立 schema `evt4570_gw0`、`evt4570_gw1`…，互不干扰）：

```bash
pip install -r requirements-dev.txt
pytest -q -n 3 --dist loadscope
```

### 验收自检脚本

服务启动后，另开一个终端跑关键判据（会新建一组自检数据，不改演示数据）：

```bash
cd backend
API_BASE=http://<部署主机>:8080/api/v1 python scripts/live_check.py
```

输出形如 `CHECK demo_gate PASS status=409 code=demo_not_verified project_stage=demo_pending`，末行 `RESULT OK`；任一判据不符则退出码 1。

## 4. 关键接口（前缀 `/api/v1`）

身份通过请求头传递：`X-Actor-Id`（操作者标识）、`X-Role`（admin / organizer / judge），缺省为 admin。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/events`、`/tracks`、`/teams`、`/projects` | 活动、赛道、队伍、项目 |
| POST | `/projects/{id}/demo-checks` | Demo 验证（pass/fail），fail 必填原因并置 demo_returned，补交 pass 自动记录 resubmit_of_id |
| POST | `/members/{id}/confirm-duplicate` | 同名/跨队人工核对确认 |
| POST | `/score-imports/preview`、`/score-imports/commit` | 线下成绩表预览与发布（xlsx/csv，版本自增，sha256 判重） |
| POST | `/score-snapshots/{id}/revise` | 修正成绩，旧版置 superseded，返回名次/获奖/入围变化 |
| POST | `/rounds`、`PUT /rounds/{id}/dimensions`、`PUT /rounds/{id}/assignments` | 轮次、权重（合计须 10000bp）、评委分配（未验证 Demo 拒绝） |
| POST | `/rounds/{id}/scores`、`GET /rounds/{id}/scores` | 在线打分；同一评委同一项目仅一条有效分，改分留历史 |
| POST | `/rounds/{id}/seal` | 封榜；封榜后禁止改分，评委间互看解禁 |
| POST/GET | `/rounds/{id}/market-votes`、`/rounds/{id}/market-results` | 市集投票与名次、加分 |
| GET | `/rounds/{id}/leaderboard` | 榜单、总分、并列检测、待裁定 |
| POST | `/rounds/{id}/tie-rules`、`/adjudications/{id}/resolve` | 同分规则登记与人工裁定回写 |

## 5. 关键页面截图与录屏（可复现）

`docs/screenshots/01-projects.png` … `07-leaderboard.png`（375×812）与 `docs/videos/demo.webm`（7 页串联约 40 秒）都是对着 `scripts/seed.py` 灌好数据的真实服务、用仓库内 `tools/` 脚本生成的：

```bash
cd tools && npm install
SHOT_BASE=http://<部署主机>:8080 node shot.mjs    # 重出 docs/screenshots/*.png，逐页打印 errors=0
SHOT_BASE=http://<部署主机>:8080 node video.mjs   # 重出 docs/videos/demo.webm
```

## 6. 与其他 EVT 工单的对接点

- **EVT-01 报名/队伍**：本仓库只读队伍与成员（`team`、`team_member`），通过 `team_id` 关联项目；报名系统负责写队伍，本系统负责同名/跨队嫌疑提示与人工确认（`duplicate_confirmation`）。
- **EVT-04 日程/场地**：活动 `event.code` 与赛道 `code` 作为跨系统对齐键；本系统不写日程表。
- **EVT-06 市集/展位**：市集投票以 `voter_key` 去重（现场扫码或工牌号），投票结果按票数降序给终选轮加分，加分表 `bonus_map` 可配（默认第 1/2/3 名 5/3/2 分）。
- **EVT-09 大屏/公示**：`GET /rounds/{id}/leaderboard` 为唯一榜单出口，含 `score_version`、`tie_pending`、`award`/`qualified` 标记，可直接轮询投屏。

## 7. 接口桩说明

- 身份未接统一登录：`X-Actor-Id`/`X-Role` 由网关注入即可，本地默认 admin 便于联调；`judge` 角色只能提交自己的分数。
- Demo 链接仅做人工现场验证，不做自动探活（现场网络不可控）；如需自动巡检，可在 `demo_check` 之外另接探活服务，不改本系统判定口径（以人工 pass 为准）。
- 短信/邮件通知、发票与支付不在本工单范围。
- 演示数据脚本 `backend/scripts/seed.py` 仅用于本地与验收演示，生产请勿执行。
