茶序（ChaXu）智慧奶茶门店运营系统
课程：软件工程实践　第 40 组
成员：廖向强、朱琪、张甜、于竹芳、雷梦婷
版本：V2.5.0　日期：2026-12-08
仓库：https://github.com/LXQ-ENG/-

一、目录结构
  doc/        各类文档
              ├─ 第40组-茶序-需求构思及描述.docx
              ├─ 第 40 组-茶序-软件需求规格说明书.docx
              ├─ 第40组-茶序-软件设计规格说明书.docx
              ├─ 用户手册.docx / 部署手册.docx / 测试报告.docx
              ├─ 开源软件质量分析报告.docx
              ├─ 开源软件泛读标注和维护报告.docx
              ├─ 开发文档/（ARCHITECTURE.md、API.md、QUALITY.md）
              └─ 图/（用例图、顺序图、类图、ER 图、部署图等 PNG）

  model/      UML 模型（Rational Rose 7.x，.mdl）
              ├─ 智慧奶茶门店运营系统 用例图.mdl
              ├─ 核心业务对象.mdl
              ├─ 扫码点单.mdl
              ├─ 制作协同.mdl
              └─ 茶序-部署图.mdl

  src/        源程序代码
              ├─ app.py             HTTP 服务与全部接口
              ├─ db.py              建库与基础数据
              ├─ core/              业务域（订单、会员、券、支付、门店、预约、通知、评价、限流、指标、分析）
              ├─ devices/           设备网关（TCP 行协议）与模拟器
              ├─ edge/              离线队列与冲突消解
              ├─ legacy/            旧 POS 导入与对账
              ├─ reports/           报表 ETL
              ├─ jobs/              定时任务
              ├─ static/            11 个前端页面
              ├─ tests/             161 个自动化测试
              ├─ tools/             行数统计、推送、备份、导出、压测、CI、文档生成
              ├─ sql/               视图与迁移脚本
              └─ deploy/            Dockerfile、docker-compose、nginx

  readme.txt  本文件

二、运行方法
  cd src
  python tools/seed_demo.py --reset      # 可选：生成演示数据
  python app.py                          # 默认 http://127.0.0.1:8000/
  浏览器打开 http://127.0.0.1:8000/ 点单；另开 /kds.html 与 /screen.html 演示出杯叫号

  环境要求：Python 3.10 及以上，零第三方依赖（仅标准库）

三、测试与规模
  cd src
  python -m unittest discover -s tests   # 161 个用例，约 15 秒
  python tools/ci_local.py               # 语法 + 测试 + 行数门槛 + 接口冒烟
  python tools/loc.py --min 10000        # 代码行数统计（当前 13105 行，其中系统主体约 10060 行）

四、说明
  1. 支付为模拟实现，用于演示完整链路，未接入真实支付渠道。
  2. 数据库为 SQLite 单文件，适合单机演示；生产环境建议换 MySQL 并开启事务隔离。
  3. 设备侧提供模拟器（python -m devices.simulator），无需真实硬件即可演示叫号与打印。
