# 茶序 API 手册（V2.1）

所有接口返回 JSON，统一结构：

```json
{ "ok": true, ... }
{ "ok": false, "error": "错误原因" }
```

约定：
- 成功 `HTTP 200`；参数错误 `400`；未找到 `404`；状态冲突 `409`；未预期异常 `500`。
- 金额单位：元，保留两位小数。
- 时间格式：`YYYY-MM-DD HH:MM:SS`。

---

## 1. 基础

### GET /api/health
```json
{ "ok": true, "service": "chaxu" }
```

### GET /api/store
```json
{ "ok": true, "store": "茶序·大学城店", "hours": "09:00-22:00",
  "queue_cups": 3, "eta_minutes": 2 }
```

### GET /api/menu
```json
{ "ok": true, "products": [
  { "sku": "MT001", "name": "招牌珍珠奶茶", "price": 16.0,
    "category": "奶茶", "available": true } ] }
```
`available=false` 表示原料不足，前端应置灰。

---

## 2. 订单与工单

### POST /api/orders
请求：
```json
{ "items": [ { "sku": "MT001", "qty": 2, "sugar": "半糖", "ice": "少冰",
               "toppings": "珍珠" } ], "channel": "miniapp" }
```
响应：
```json
{ "ok": true, "order_id": 1, "pickup_no": "A001", "amount": 32.0,
  "eta_minutes": 0 }
```
错误：购物车为空 400；商品不存在 400；原料不足 400。

### POST /api/orders/{id}/pay
模拟微信支付回调，创建制作工单。
```json
{ "ok": true, "order_id": 1, "pickup_no": "A001", "seq_no": 1,
  "ahead_cups": 0, "eta_minutes": 0 }
```
重复支付：`400 订单状态为 制作中，不能支付`。

### GET /api/orders/{id}
```json
{ "ok": true, "order": {
  "order_id": 1, "pickup_no": "A001", "status": "MAKING",
  "status_cn": "制作中", "amount": 32.0,
  "items": [ { "sku": "MT001", "name": "招牌珍珠奶茶", "qty": 2,
               "sugar": "半糖", "ice": "少冰" } ],
  "tasks": [ { "task_id": 1, "seq_no": 1, "status": "QUEUED" } ],
  "ahead_cups": 0, "eta_minutes": 0 } }
```
状态取值：`PENDING / MAKING / READY / DONE / CANCELLED`。

### POST /api/orders/{id}/cancel
仅 `PENDING` 可取消。

### GET /api/kds
后厨队列（含商品与口味）：
```json
{ "ok": true, "tasks": [ { "task_id": 1, "seq_no": 1, "status": "QUEUED",
  "priority": 0, "pickup_no": "A001", "items": [...] } ] }
```

### POST /api/kds/{task_id}/start | finish | priority
- `start`：QUEUED → MAKING
- `finish`：→ DONE，按配方扣减原料；订单全部工单完成后转 READY
- `priority`：置顶加急

### POST /api/call
叫下一位（READY 中序号最小的），同时向设备发件箱写入 `CALL` 与 `PRINT` 指令。
```json
{ "ok": true, "pickup_no": "A001" }
```
无待叫号：`409`。

### GET /api/screen
```json
{ "ok": true, "calling": "A001", "called_at": "2026-12-07 12:00:00",
  "ready": ["A001", "A002"] }
```

### POST /api/pickup
```json
{ "pickup_no": "A001" }
```
响应：`{ "ok": true, "order_id": 1, "pickup_no": "A001" }`
无效或未完成：`404`。

---

## 3. 会员

### POST /api/members
```json
{ "phone": "13800001234", "nickname": "小李" }
```
返回会员对象（含 `level / points / total_spent`）。手机号格式错误或重复注册：400。

### GET /api/members/{phone}
返回会员资料；不存在 404。

### GET /api/members/{phone}/coupons
返回该会员券包（含券名、面额、有效期、状态）。

---

## 4. 优惠券

### POST /api/coupons/issue
```json
{ "template_id": "CP-FULL20", "member_id": 1 }
```
返回券码、有效期。

### POST /api/coupons/validate
```json
{ "code": "CX8XWXABCVL3", "amount": 25, "member_id": 1 }
```
可用：`{ "ok": true, "discount": 3.0 }`
不可用：400 + 原因（已使用 / 已过期 / 未满足门槛 / 不属于当前会员）。

---

## 5. 权限与审计

### POST /api/auth/login
```json
{ "username": "admin", "password": "admin123" }
```
返回 `{ "ok": true, "token": "...", "role": "admin", "exp": 1796... }`

内置账号（演示用，生产必须改）：

| 账号 | 密码 | 角色 |
|---|---|---|
| admin | admin123 | 全部权限 |
| manager | manager123 | 订单/工单/库存/报表/会员/券/审计读 |
| cashier | cashier123 | 订单读、支付、工单完成、券核销 |
| viewer | viewer123 | 仅报表读 |

### GET /api/audit
最近 50 条审计记录。

---

## 6. 设备与边缘

### GET /api/devices
```json
{ "ok": true, "devices": [ { "device_id": "SCR-01", "device_type": "screen",
  "status": "ONLINE", "last_seen": "..." } ], "pending_commands": 0 }
```

### GET /api/edge
```json
{ "ok": true, "queue_depth": 0, "conflicts": [] }
```

### POST /api/edge/conflicts/{id}/resolve
```json
{ "resolution": "LOCAL" }
```
`LOCAL` 以本地为准，`REMOTE` 以云端为准。

---

## 7. 支付与报表

### POST /api/payments
```json
{ "order_id": 1, "amount": 32.0, "channel": "WECHAT" }
```

### GET /api/payments/summary
```json
{ "ok": true, "date": "2026-12-07",
  "summary": { "WECHAT": { "count": 2, "amount": 53.0, "refunded": 0.0 },
               "_total": { "count": 2, "amount": 53.0, "refunded": 0.0 } } }
```

### POST /api/payments/reconcile
```json
{ "channel": "WECHAT", "bill_date": "2026-12-07" }
```
返回 `balanced / diff_total / missing_in_bill / missing_locally / amount_mismatch`。

### GET /api/reports/daily
生成并返回今日日结：营业额、订单数、出杯数、平均与 P90 等待、超时单数。

### GET /api/admin/summary | /api/admin/materials | POST /api/admin/restock
看板汇总、原料库存、补货（`{ "material_id": "M01", "qty": 5 }`）。
