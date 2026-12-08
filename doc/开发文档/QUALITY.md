# 茶序 · 质量报告（V2.1）

> 对应课程实践"高质量：对质量提出明确要求且可验证"。本文件列出指标、当前值、验证命令。

## 1. 质量指标

| 指标 | 目标 | 当前值 | 验证方式 |
|---|---|---|---|
| 单元 + 集成测试数 | ≥ 60 | **70** | `python -m unittest discover -s tests -v` |
| 测试通过率 | 100% | **100%** | 同上（最近一次 70/70） |
| 接口错误码规范 | 非 200 响应必须含 `error` | 100% | `tests/test_api.py` 的 4 个负向用例 |
| 设备协议覆盖 | 握手/心跳/指令/重连 | 已覆盖 | `tests/test_devices.py`（6 例） |
| 离线同步 | 断网写队列、恢复后合并 | 已覆盖 | `tests/test_sync.py`（6 例） |
| 导入幂等 | 同文件导入两次数据不变 | 已覆盖 | `tests/test_legacy.py`（6 例） |
| 支付一致性 | 重复回调/超额退款被拒 | 已覆盖 | `tests/test_payments.py`（10 例） |
| 代码行数 | ≥ 10,000 | 见 `loc.txt` | `python tools/loc.py --min 10000` |
| 语法检查 | 全部通过 | 100% | `python -m compileall -q .` |

## 2. 测试分布

| 测试文件 | 用例数 | 覆盖内容 |
|---|---|---|
| test_api.py | 6 | 下单→支付→制作→叫号→取餐全链路、负向响应 |
| test_devices.py | 6 | 握手注册、指令下发、Base64 打印、心跳、异常握手、离线重试 |
| test_sync.py | 6 | 入队、成功同步、冲突检测、冲突消解、失败重试、FIFO 顺序 |
| test_legacy.py | 6 | 名称映射、解析容错、幂等导入、对账、dry-run、校验和稳定 |
| test_members.py | 8 | 注册/重复/手机号、积分倍率、等级边界、兑换、流水、统计、Top |
| test_coupons.py | 10 | 模板、发券、门槛、折扣、核销一次、归属、过期、列表与统计 |
| test_rbac_audit.py | 11 | 登录、权限矩阵、令牌篡改/过期、建用户规则、审计查询/高危/统计 |
| test_reports.py | 6 | 日结、P90、时段、商品结构、CSV、幂等 |
| test_payments.py | 10 | 支付单、重复确认、退款（部分/全额）、账单幂等、对账差异、汇总 |

## 3. 已知问题与限制（如实记录）

| 编号 | 问题 | 影响 | 计划 |
|---|---|---|---|
| Q1 | 支付为模拟回调，未接真实微信商户 | 不能真实收款 | 第二次迭代接沙箱 |
| Q2 | SQLite 单机，未做读写分离 | 压测并发上限低 | 第三次迭代评估迁移 MySQL |
| Q3 | 设备网关无鉴权（局域网内） | 内网可被伪造设备连入 | 增加设备密钥校验 |
| Q4 | 令牌不可主动吊销 | 泄露后只能等过期 | 增加黑名单表 |
| Q5 | 报表口径以"已支付"为准，未区分退款 | 退款后营业额需人工修正 | 报表按 refunded 扣减 |

## 4. 质量活动

- **代码评审**：模块间通过接口文档（`docs/API.md`）对齐，提交前跑全量测试；
- **CI**：`.github/workflows/ci.yml` 在 Python 3.10/3.11/3.12 上跑测试与行数门槛；
- **缺陷管理**：缺陷按 S1~S4 分级，S1/S2 必须关闭才能合并；
- **回归**：每次改动后 `python -m unittest discover` 全量回归（约 6 秒）。

## 5. 复现步骤

```bash
python -m unittest discover -s tests -v      # 70 个用例
python tools/loc.py                          # 行数统计
python -m compileall -q app.py core devices edge legacy reports tools
```
