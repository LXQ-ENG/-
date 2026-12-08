# 茶序 ChaXu · 智慧奶茶门店运营系统

## 仓库结构

```
doc/     各类文档（需求、设计、用户手册、部署手册、测试报告、开源软件报告、开发文档、配图）
model/   UML 模型（Rational Rose .mdl：用例图、核心业务对象、扫码点单、制作协同、部署图）
src/     源程序代码（app.py、core/、devices/、edge/、legacy/、reports/、jobs/、static/、tests/、tools/、sql/、deploy/）
readme.txt  目录与运行说明
```

运行：`cd src && python app.py`（详见 readme.txt）


> 《软件测试技术》课程实践（第 40 组）第一次迭代交付物：一个**可直接运行**的奶茶门店运营原型系统。

以「制作队列」为中心组织门店运营：顾客扫码点单 → 在线支付（模拟）→ 生成制作工单 → 后厨按队列制作 → 叫号 → 取餐核销，制作完成即按配方扣减原料，库存低于安全线自动预警。


## 规模与质量（自动统计，可复现）

| 指标 | 当前值 | 验证命令 |
|---|---|---|
| 代码行数 | **10060** | `python tools/loc.py --min 10000` |
| 测试用例 | **161 个全通过** | `python -m unittest discover -s tests` |
| 子系统 | 12 个（API/设备/边缘/遗留/会员/券/支付/报表/通知/门店/预约/评价） | — |
| 一键本地 CI | 语法 + 测试 + 行数门槛 + 接口冒烟 | `python tools/ci_local.py` |

> 课程要求"规模性 > 10000 行"由 `tools/loc.py` 直接判定，CI 中低于阈值即失败。

## 快速开始

```bash
cd chaxu
python app.py
```

然后打开 <http://127.0.0.1:8000/>（Windows 也可直接双击 `run.bat`）。

- 顾客点单：<http://127.0.0.1:8000/>
- 后厨 KDS：<http://127.0.0.1:8000/kds.html>
- 叫号屏：<http://127.0.0.1:8000/screen.html>
- 店长看板：<http://127.0.0.1:8000/admin.html>

无需安装任何第三方依赖（只用 Python 3 标准库 + SQLite），首次启动自动建库并写入演示数据。

> 建议开三个浏览器标签：点单 → 后厨 → 叫号屏，即可完整演示一遍「下单—制作—叫号—取餐」。

## 演示剧本（5 步）

1. **点单页**：加入「招牌珍珠奶茶 ×2」，选甜度/冰量 → 提交订单（得到 A001）→ 模拟支付；
2. 页面显示取餐号、前面还有几杯、预计等待时间；
3. **后厨页**：工单出现在队列里 → 点「开始制作」→ 点「完成」（此时原料按配方扣减）；
4. **叫号屏**：点「叫下一位」，屏幕显示 A001 并语音播报；
5. **叫号屏**输入 A001 → 「核销取餐」；回到点单页看到状态变为「已完成」；**店长看板**里营业额、出杯数、平均取餐时长同步更新。

## 功能

| 模块 | 说明 |
|---|---|
| 扫码点单 | 按分类展示商品，原料不足自动置灰；可选甜度、冰量、数量 |
| 在线支付 | 模拟微信支付回调；重复支付、非待支付状态会被拒绝 |
| 排队叫号 | 生成取餐号 A001…；叫号屏轮播 + 语音播报 + 待取清单 |
| 制作协同 | 工单队列（序号/优先级/状态），支持开始、完成、置顶加急 |
| 取餐核销 | 按取餐号核销，订单转为已完成 |
| 库存与预警 | 制作完成自动按配方扣减；低于安全库存标红并给出补货建议 |
| 经营看板 | 营业额、下单数、出杯数、平均取餐时长、库存预警 |

## 子系统（V2，面向"规模性/系统性/综合性"）

| 子系统 | 目录 | 说明 | 技术 |
|---|---|---|---|
| API 网关 | `app.py` | 订单/工单/库存/看板等 17 个接口 | Python 标准库 |
| 设备网关 | `devices/` | 叫号屏/打印机/制茶机的 TCP 行协议接入，含发件箱重试与设备模拟器 | TCP、行协议、Base64 |
| 边缘同步 | `edge/` | 断网排队、按版本合并、冲突登记与消解 | SQLite、乐观并发 |
| 遗留适配 | `legacy/` | 旧 POS CSV 导入（字段映射、幂等去重、对账报告） | CSV、ETL |
| 会员域 | `core/members.py` | 注册、积分、四档等级（普通/银/金/黑金）、积分兑换 | SQLite |
| 优惠券 | `core/coupons.py` | 满减/折扣券、发放、门槛校验、核销、过期扫描 | SQLite |
| 权限 | `core/rbac.py` | 4 种角色、权限矩阵、PBKDF2 口令、HMAC 令牌 | hashlib / hmac |
| 审计 | `core/audit.py` | 谁对什么做了什么、前后值、高危操作清单 | SQLite |
| 报表 ETL | `reports/etl.py` + `sql/views.sql` | 日结、时段分布、商品结构、P90 等待、CSV 导出 | SQL 视图 |
| 前端 | `static/` | 点单、KDS、叫号屏、店长看板 | HTML/CSS/JS |
| 测试 | `tests/` | 24 个用例：接口全链路、设备协议、同步冲突、导入幂等 | unittest |

架构与取舍见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

### 设备联调（另开两个窗口）

```bash
python -m devices.gateway                 # 设备网关 :9100
python -m devices.simulator --type screen --id SCR-01
```

叫号时，屏幕模拟器会收到 `CMD <id> CALL A001`，打印机会收到 Base64 的票据文本；
断线时指令留在发件箱，重连后继续下发。

### 遗留 POS 导入与对账

```bash
python -m legacy.pos_import --csv samples/pos_2026-12-01.csv --reconcile 2026-12-01
```

### 行数与质量门槛

```bash
python tools/loc.py --min 10000    # CI 用：低于 1 万行直接失败
python -m unittest discover -s tests -v
```
## 技术方案

- **后端**：Python 3 标准库 `http.server`（多线程）+ SQLite；零第三方依赖，启动即用。
- **前端**：原生 HTML/CSS/JS，4 个页面通过 `fetch` 轮询接口，无构建步骤。
- **数据**：`products / materials / recipe / orders / order_items / tasks / calls / settings` 八张表。
- **并发**：业务写入用可重入锁串行化，避免同一时刻两个人抢到同一个取餐号。

### 接口一览

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查 |
| GET | `/api/store` | 门店信息、排队杯数、预计等待 |
| GET | `/api/menu` | 商品列表（含是否可制作） |
| POST | `/api/orders` | 创建订单（待支付） |
| POST | `/api/orders/{id}/pay` | 模拟支付，生成制作工单 |
| GET | `/api/orders/{id}` | 订单详情（状态、取餐号、前面几杯、ETA） |
| POST | `/api/orders/{id}/cancel` | 取消待支付订单 |
| GET | `/api/kds` | 后厨工单队列 |
| POST | `/api/kds/{id}/start` / `finish` / `priority` | 开始制作 / 完成 / 加急 |
| POST | `/api/call` | 叫下一位（待取餐中序号最小的） |
| GET | `/api/screen` | 叫号屏状态 |
| POST | `/api/pickup` | 按取餐号核销 |
| GET | `/api/admin/summary` | 今日经营数据 + 库存预警 |
| GET | `/api/admin/materials` | 原料库存 |
| POST | `/api/admin/restock` | 补货 |

## 测试

```bash
python -m unittest discover -s tests -v
```

6 个端到端用例，覆盖：菜单可用性、下单→支付→制作→叫号→取餐全链路、原料扣减正确性、重复支付被拒、空购物车被拒、无效取餐号 404、加急置顶。

## 目录结构

```
chaxu/
├── app.py          # HTTP 服务 + 业务接口
├── db.py           # 表结构、演示数据、配方
├── static/         # 4 个前端页面 + 样式
├── tests/          # 端到端接口测试
├── doc/            # 需求文档与模型图（第一次迭代）
├── run.bat         # Windows 一键启动
└── README.md
```

## 后续迭代计划

- 第二次迭代：真实微信支付接入（沙箱）、多门店与跨店调拨、顾客端移动适配；
- 第三次迭代：性能压测（JMeter 50 并发）、库存预测模型、完整测试报告与演示视频。

## 团队（第 40 组）

| 角色 | 姓名 | 负责 |
|---|---|---|
| 组长 / 需求与架构 | 廖向强 | 需求与文档、系统架构、订单与工单服务 |
| 后端开发 | 朱琪 | 支付回调、库存与预测 |
| 前端 / 小程序 | 张甜 | 顾客端点单与进度页 |
| 门店端开发 | 于竹芳 | 后厨 KDS、叫号屏 |
| 测试与部署 | 雷梦婷 | 用例设计与测试、部署与演示 |

## 说明

本项目为课程实践演示系统，支付为**模拟**流程，不涉及真实资金；演示数据（商品、配方、库存）可在 `db.py` 中修改。
