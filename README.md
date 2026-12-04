# 员工扫码签到核验接口（S3-MINI-059）

实现 `POST /api/mini/staff/checkins`：活动员工扫会员电子票二维码时，一次请求内完成角色校验、验签、票与活动归属校验、签到时间窗校验、幂等写入与审计，并返回 8 种结果码之一。

技术栈：Python 3.11+ / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16。全部数据为虚构数据，仓库不含客户名称、真实个人信息或任何密钥。

## 接口契约

请求（`Content-Type: application/json`）：

```json
{
  "event_id": "6f1c2a44-6a4b-4a3e-9d0f-6b1f0f2a9c11",
  "qr_payload": "v1.TI-20260520-9f2c.1796351700.<hmac>",
  "client_scan_at": "2026-05-20T17:55:00+08:00"
}
```

- 仅 `event_staff`、`site_admin` 可调用；其他角色 403 `FORBIDDEN_ROLE`，未登录 401。
- `client_scan_at` 写入审计明细（`audit_logs.detail.client_scan_at`），服务端时间窗一律以服务器时钟为准，防止客户端改时间。
- 请求体缺字段、`qr_payload` 为空或超过 512 字符返回 422。

响应为严格白名单 JSON（`extra="forbid"`），`result` 取以下 8 值之一：

| result | HTTP | 含义 | 附加字段 |
|---|---|---|---|
| `ok` | 200 | 签到成功 | `attendee_name`、`company`、`ticket_last4`、`first_time_at_site` |
| `already_checked_in` | 200 | 同一张票已签到 | `first_checkin_at`、`operator_name` |
| `expired_code` | 200 | 二维码已过期 | — |
| `bad_signature` | 200 | 签名不符或票号不存在 | — |
| `wrong_event` | 200 | 票属于其他活动 | `correct_event_title` |
| `revoked` | 200 | 票已作废 | — |
| `not_confirmed` | 200 | 报名待审核或候补 | — |
| `outside_window` | 200 | 不在签到时间窗内 | — |

业务结果一律 200，只有三类 HTTP 异常：身份 401/403、活动不可见 404、限流 429。404 使用 `{"detail":{"error_code":"EVENT_NOT_FOUND","message":"活动不存在"}}` 错误信封，不属于 8 个 `result` 码。

## 关键实现

**判定顺序**（`app/services/checkin.py`）：`bad_signature → expired_code → wrong_event → revoked → not_confirmed → already_checked_in → outside_window → ok`，短路返回，每个分支恰好写一条审计。

**验签**：`v1.<ticket_no>.<expires_epoch>.<hmac_sha256_hex>`，HMAC-SHA256 覆盖版本、票号与过期时间；密钥只从 `TICKET_HMAC_SECRET` 读取，代码中无默认值，缺失时进程直接拒绝启动。签名不符与票号不存在统一返回 `bad_signature`，不区分「票不存在」，避免枚举。

**时间窗**：`[开始时间 - CHECKIN_OPEN_MINUTES, 结束时间 + CHECKIN_CLOSE_MINUTES]`，默认 120 / 60 分钟，环境变量可配。

**并发幂等**：`event_checkins` 对 `signup_id` 建部分唯一索引（`WHERE deleted_at IS NULL`），写入使用 `INSERT ... ON CONFLICT DO NOTHING RETURNING id`；返回空行即判定为 `already_checked_in`，因此并发两次扫码只会落一条签到记录，不会抛 500。签到行与 `checkin.created` outbox 事件在同一事务提交。

**审计**：每次核验（含失败与限流）写一条 `audit_logs`，包含员工、活动、结果码、时间与必要上下文；审计使用独立事务，签到事务回滚不会抹掉失败记录。

**限流**：每员工每秒 5 次。默认进程内令牌桶；多进程部署设 `RATE_LIMIT_BACKEND=redis` 并提供 `REDIS_URL`，两种实现遵循同一 `RateLimiter` 协议（`app/services/ratelimit.py`）。

**隐私**：响应模型没有任何联系方式字段；`ticket_no` 只返回后 4 位；测试对响应做递归键检查，确保 `phone` / `mobile` / `email` / `wechat` / `weixin` 都不出现。

## 目录结构

```text
app/
  api/mini/staff_checkins.py  # POST /api/mini/staff/checkins
  api/deps.py                 # db / viewer / clock / limiter 依赖
  core/config.py              # 全部配置来自环境变量
  db/base.py                  # Base + 七字段审计列
  models/event.py             # events / event_signups / event_checkins / audit_logs / outbox_events
  schemas/checkin.py          # 请求与白名单响应模型
  services/ticket.py          # 票据签名与验签
  services/checkin.py         # 8 结果码判定与幂等写入
  services/audit.py           # 独立事务审计
  services/ratelimit.py       # 进程内 / Redis 限流
  iam/stub.py                 # S2-IAM 本地桩（生产替换点）
migrations/versions/0001_checkin_tables.py
tests/                        # 7 个测试文件
```

## 快速开始

前置条件：Python 3.11+、PostgreSQL 16、可创建数据库的本地账号。

```bash
python -m venv .venv && . .venv/Scripts/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt

export DATABASE_URL="postgresql+psycopg://postgres@127.0.0.1:5432/demo2229"
export TICKET_HMAC_SECRET="$(python -c 'import secrets;print(secrets.token_urlsafe(32))')"
createdb -h 127.0.0.1 -U postgres demo2229
alembic upgrade head
uvicorn app.main:app --port 8000
```

生成一张演示票据并调用：

```bash
python scripts/seed_demo.py     # 打印 event_id 与 qr_payload
curl -sS -i http://127.0.0.1:8000/api/mini/staff/checkins \
  -H "Authorization: Bearer demo-staff-token" \
  -H "Content-Type: application/json" \
  -d '{"event_id":"<打印值>","qr_payload":"<打印值>","client_scan_at":"2026-05-20T17:55:00+08:00"}'
```

`demo-staff-token` / `demo-admin-token` / `demo-member-token` 是本地桩令牌，生产环境不生效。

## 测试

测试连接真实 PostgreSQL 16；`tests/conftest.py` 自动创建 `TEST_DATABASE_URL` 指定的测试库（默认 `demo2229_test`，库名必须含 `test`），先跑 Alembic 迁移再逐用例清表。

```bash
export TEST_DATABASE_URL="postgresql+psycopg://postgres@127.0.0.1:5432/demo2229_test"
export TICKET_HMAC_SECRET="test-only-secret"
python -m pytest
```

预期：`33 passed`。覆盖：

| 文件 | 对应验收标准 |
|---|---|
| `tests/test_result_codes.py` | 标准 1：8 种结果码各有用例，且集合断言与 `RESULT_CODES` 完全一致 |
| `tests/test_concurrency.py` | 标准 2：两线程 Barrier 同时提交同一张票，断言仅 1 条签到、结果为 `{ok, already_checked_in}` |
| `tests/test_authz.py` | 标准 3：会员 403、匿名 401、site_admin 200、他站活动 404 |
| `tests/test_audit.py` | 标准 4：失败核验逐条写审计；成功写审计并落 `checkin.created` outbox |
| `tests/test_no_pii.py` | 标准 5：成功与失败响应递归无联系方式键 |
| `tests/test_rate_limit.py` | 硬要求：同秒第 6 次 429 并记 `rate_limited`；另一员工不受影响 |
| `tests/test_hardening.py` | 复验回归：非 ASCII 签名与越界 epoch 返回 `bad_signature` 不 500、`client_scan_at` 入审计、DB `qr_expires_at` 生效、软删活动标题不外泄、活动结束后重扫返回 `already_checked_in`、孤立代理项返回 422 |

## 依赖与对接点

- **S2-IAM（身份、角色与数据范围）**：本单按约定用 `app/iam/stub.py`，`viewer_from_request` 从 Bearer 令牌解析 `Viewer{user_id, org_id, site_id, roles}`。生产替换该函数即可，路由与业务逻辑不变。角色只来自 IAM，请求体无法提权。
- **活动/报名表**：本单按工单约定消费 `events`（`title`、`start_at`、`end_at`、`site_id`、`deleted_at`）与 `event_signups`（`event_id`、`user_id`、`status`、`ticket_no`、`ticket_revoked_at`、`qr_expires_at`、`attendee_name`、`company_name`）。`expired_code` 取签名过期时间与 `event_signups.qr_expires_at` 中较早者；这些表由活动与报名工单维护；本仓库迁移包含最小可运行版本，集成时以客户主库迁移为准。
- **事件总线**：`checkin.created` 写入 `outbox_events`，由既有 outbox 投递器消费；本单不实现投递器。

## 验收对照

| 客户验收原文 | 实现/测试 |
|---|---|
| 1. 8 种 result 结果码各有至少 1 个测试用例，全部通过 | `tests/test_result_codes.py`，参数化覆盖 8 值 |
| 2. 同一张票并发提交 2 次只写入 1 条签到记录（并发测试） | `tests/test_concurrency.py::test_two_concurrent_scans_write_one_row` |
| 3. 非员工账号调用返回 403（有测试） | `tests/test_authz.py::test_member_is_forbidden` |
| 4. 失败的核验同样写入审计日志（有测试） | `tests/test_audit.py::test_failed_verifications_write_audit_rows` |
| 5. 响应 JSON 递归检查不含 phone、email、wechat 键（有测试） | `tests/test_no_pii.py` |

## 不包含

二维码生成页面、活动后台、门禁硬件对接、报表导出。`checkin.created` 事件与签到同事务写入 `outbox_events`，由平台事件投递组件消费；本单按微服务边界不重复实现投递组件。

## 已知边界

- 重复扫码（含活动结束后）返回 `already_checked_in`；只有首次扫码在活动结束 60 分钟后才返回 `outside_window`。
- 非 ASCII 签名段与超出 2100 年的签名过期时间统一按 `bad_signature` 处理，会写审计，不会 500。

- 数据库层使用 PostgreSQL 16 实测；测试依赖本机实例，不依赖任何云服务或出境网络。
- 每员工令牌桶限流；单实例默认进程内实现，多副本部署可切换 Redis 后端（同一限流协议）。
- 票据与报名表按工单统一约定建模；若客户主库已有同名表，以主库迁移为准，本仓库迁移只补齐本单所需的约束与索引。
