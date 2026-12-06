# FinTrace-CN

**一个离线优先、可验证的 A 股研究系统。** 数字来自带时点的数据快照，计算由 Python 完成，
每个结论都能回到证据、公式和原文；证据不足或有冲突时，系统**主动拒绝下结论**。

[![Quality gate](https://github.com/U-bito210/Fintrace/actions/workflows/ablation.yml/badge.svg)](https://github.com/U-bito210/Fintrace/actions/workflows/ablation.yml)

> 工程实践与研究辅助项目，不构成投资建议，不连接券商账户，不承诺任何收益。

## 它是什么

普通金融问答最容易犯的错，是把「模型记忆 / 实时数据 / 计算结果 / 叙事」混成一团，于是错在哪里
无人可查。FinTrace-CN 把它们拆成四层，**LLM 不拥有其中任何一项权力**：

| 层 | 职责 | 位置 |
|---|---|---|
| ① Provider | 提供带来源、时点（`available_at`）、口径的事实 | `src/cn/providers/` |
| ② 确定性引擎 | TTM、单季、同比、PE/PB/PS、同行估值 | `src/cn/periods.py`、`valuation.py`、`normalization/`、`analysis/` |
| ③ Evidence Ledger | 事实、公式与输入→输出依赖，一切结论从这里的 ID 出发 | `src/cn/evidence.py` |
| ④ Validator | 决定结论**能否输出**（fail-closed） | `src/validation/` |

LLM 只做两件事：在已注册的工具里选工具、写受约束的文字。

```mermaid
flowchart LR
    Q[研究问题] --> S[A 股代码标准化]
    S --> P[版本化快照 / Provider]
    P --> T[结构化研究工具]
    T --> R[ResearchState 与 Evidence Ledger]
    R --> C[确定性计算]
    C --> V{Validator}
    V -->|通过或非阻断警告| O[工作台 / API / Markdown / Excel]
    V -->|关键错误| B[拒绝结论 + 修复提示]
```

## 当前状态（2026-12-05）

| 项 | 状态 |
|---|---|
| 离线测试 | **1913 passed / 0 failed**（`pytest -m "not integration"`，全离线、不依赖密钥） |
| CI | 四个作业全绿：Python 3.11 / 3.12 / 3.13、容器构建 |
| 真实模型评测 | 四变体真实消融，11 用例版见 `docs/development/REAL_ABLATION_20261206.md`（7 用例版留档在 20261205），不是 dry-run |
| 数据快照 | 128 只 @2026-09-23（历史夹具）+ 128 只 @2026-12-04（当前数据），`data/` 不入库、按需采集 |
| 已实现 | 文档智能、财务规范化、研报纠错、相对估值（含三情景与敏感性）、证据图谱、结论护照、脆弱性、时间重验证、对抗测试、每日复盘 |
| 未实现 | DCF、多 Agent、MCP、产业链（`docs/development/cards/` 里只有设计） |
| 已知短板 | 入口脚本仍有 2395 行（已拆出 styles / data / ui / present / pages 五层，剩余页面待迁）；26 条用例需要本地快照（缺失时显式跳过） |

## 本地跑起来（约 10 分钟，含依赖安装）

需要 **Python 3.11 或以上**（CI 覆盖 3.11 / 3.12 / 3.13；本机也在 3.14.7 上从零装过并跑通，见
[首次运行记录](docs/development/FIRST_RUN_20261205.md)）与 PowerShell 或等价终端。

~~~powershell
git clone https://github.com/U-bito210/Fintrace.git
cd Fintrace
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python scripts\bootstrap_demo.py
python -m streamlit run workbench.py
~~~

实测耗时（2026-12-05，干净 clone、Python 3.14.7）：建虚拟环境 15 秒，装依赖 **约 6 分钟**
（取决于网络与缓存），生成演示数据 0.3 秒，Streamlit 首次启动约 25 秒。所以「跑起来」是
**十分钟级**，不是五分钟——这里如实写。

如果 PowerShell 拒绝执行激活脚本，二选一：`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`，
或者跳过激活、直接用 `.venv\Scripts\python.exe` 执行后面的命令。

打开 <http://localhost:8501>，按这个顺序看：

1. **成功案例**：快照 → 证据 DAG → 同行估值 → 允许输出；
2. **阻断案例**：删掉总股本证据 → Validator 阻断估值与报告；
3. **每日复盘**：注意页面明确标注的 `synthetic_demo`，它不是实时行情。

`bootstrap_demo.py` 只生成确定性的 illustrative 数据，不访问网络，也不使用真实公司财务数字。

macOS / Linux 把激活换成 `source .venv/bin/activate`、路径分隔符换成 `/` 即可。

## 它现在能做什么

- 沪 / 深 / 北 A 股代码与中文名标准化；
- 版本化快照与可选 Tushare / AKShare 在线 Provider，Point-in-Time 控制（`available_at <= research_as_of`）；
- FY / Q1 / H1 / 9M 累计报表 → 单季与 TTM 的确定性推导；
- PE / PB / PS 同行估值、IQR 离群处理、金融机构适用性边界；
- 年报 PDF 解析、表格定位、研报 Claim 抽取与 13 类纠错（规则判定，模型零参与）；
- 主张-证据图谱、结论护照五态校验、脆弱性与时间重验证；
- FastAPI 契约、Streamlit 工作台（27 页）、A 股每日复盘；
- 证据包导出与审计回放，以及可重放的 Run Manifest。

## 怎么验证它

~~~powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q -m "not integration" -p no:cacheprovider   # 全量离线
python scripts\smoke_workbench.py                                # 加载全部工作台页面
python scripts\run_agent_ablation.py --dry-run --output output\agent_ablation
python scripts\check_ablation_thresholds.py output\agent_ablation\ablation_results.json
~~~

- `--dry-run` 用 mock provider，只证明评测器与工具契约的确定性，**不代表模型能力**；真实评测的命令与读数见 [EVALUATION.md](EVALUATION.md) 与 [真实消融记录](docs/development/REAL_ABLATION_20261205.md)。
- 少数用例断言本地真实 Tushare 快照（`data/` 按规则不入库）。快照缺失时它们**显式跳过**并写明缺哪个 `snapshot_id`，不会假装通过，见 [运行说明 §6](docs/RUN_GUIDE.md)。

## 数据与合规边界

- `data/`、`output/`、`.env` 一律不入库；仓库不含 API Key、付费原始数据或受版权保护的公告全文；
- 演示数据由代码生成，标记为 `illustrative_demo_not_for_investment`；
- 在线 Provider 失败时返回 `error` / `partial` / 明确标注的 synthetic fallback，**不编数字**；
- 历史快照永远不会显示为实时行情；
- 第三方依赖与许可逐项核实，见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

完整边界见 [LIMITATIONS.md](LIMITATIONS.md) 与 [DATA_SOURCES.md](DATA_SOURCES.md)。

## 仓库结构

```text
src/cn/           A 股领域主干（期间、证据、估值、文档、分析、纠错、图谱、护照…）
src/agents/       工具契约与提示词注册表（21 个工具，提示词零硬编码）
src/validation/   确定性校验器（15 个）
src/llms/         厂商中立的模型客户端（模型元数据唯一来源）
api.py            FastAPI（统一 status/data/meta/error 信封）
workbench.py      Streamlit 入口（748 行：导航 + main + import）
workbench/        工作台分层：styles（视觉）/ data（取数）/ ui（外框）/ present（格式化）/
                  pages（14 个页面模块）/ demo（13 个演示页）
scripts/          采集、构建、评测、冒烟、彩排
tests/            离线单元 / 契约 / Golden 用例
docs/             运行说明、架构、评测、开发文档与任务卡
```

## 文档

- [本地运行与自测](docs/RUN_GUIDE.md)
- [架构说明](ARCHITECTURE.md)
- [评测方法](EVALUATION.md) 与 [真实消融记录](docs/development/REAL_ABLATION_20261205.md)
- [数据来源与口径](DATA_SOURCES.md)、[估值方法](VALUATION_METHODOLOGY.md)
- [限制与合规](LIMITATIONS.md)
- [路线图](docs/ROADMAP.md)、[贡献指南](CONTRIBUTING.md)
- [给接手者的文件导览](docs/PROJECT_FILE_GUIDE.md)

## 项目来源与个人工作

本项目基于开源的 Agentic-Analyst/stock-analyst 进行 A 股方向的二次开发：移除了美股新闻、DCF、
加密资产与通用多 Agent 流水线，重建了 A 股 Provider 与标准 Schema、Point-in-Time 快照、期间引擎、
Evidence Ledger、确定性同行估值、Validator 闸门、Agent 评测与工作台。上游的版权与许可信息保留在
[LICENSE](LICENSE) 与 Git 历史中。

## License

Apache-2.0，见 [LICENSE](LICENSE)。
