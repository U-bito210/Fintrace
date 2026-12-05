# 贡献指南

谢谢你愿意看这个项目。它最看重的不是功能数量，而是**每个数字都能被复核、每个结论都能被追溯**。
下面几条规则都服务于这一点。

## 环境与命令

需要 Python 3.11 或以上，CI 矩阵覆盖 3.11 / 3.12 / 3.13。3.14 在本机干净 clone 上全量通过，但 GitHub 的 3.14 作业失败且原因未定位，暂不进矩阵。
提交涉及解释器差异的改动时，请说明你在哪个版本上验证过。

~~~powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python scripts\bootstrap_demo.py                     # 生成确定性演示快照
python -m pytest -q -m "not integration" -p no:cacheprovider
python scripts\smoke_workbench.py                    # 加载全部工作台页面
python -m ruff check workbench.py workbench/        # 重构过的工作台层：未用 import / 重定义 / 未用变量
git diff --check
~~~

默认测试**完全离线**：不访问网络、不读 `.env`、不依赖墙钟。真实 Provider 或模型调用必须打
`integration` marker 并显式提供凭据，否则不要写进默认套件。

## 三条不能破的规则

1. **零静默、零猜测。** 判不准就给 `None` / 跳过 + 显式 warning；不允许填 0、填"参考值"、
   或用模型补数字。新增分支时，问自己"这条路径失败时，用户能不能看见原因"。
2. **不用模型文本冒充事实。** 展示层出现的数字只能来自 Provider、确定性计算或证据账本；
   `illustrative` 数据任何时候不得显示为实时行情。
3. **判据是失败集合，不是通过数。** 改完对比 `pytest` 的失败清单；通过数变化要能逐条解释
   （新增用例 / 修复 / 快照重建）。

## 数据与密钥

- `data/`、`output/`、`.env` 一律不入库；不要提交 API Key、付费原始数据或受版权保护的公告全文；
- 需要真实快照的用例用 `tests/_snapshots.py` 的 `requires_snapshots(...)` 显式跳过，
  **不要**为了让它跑通去改断言或伪造快照；
- 新增依赖要同步 `THIRD_PARTY_NOTICES.md`（许可证以官方源核实，不凭记忆）。

## 代码约定

- **提示词只进注册表**：`src/agents/prompts/templates/<name>.<version>.md` + `registry.lock.json`，
  业务代码里不出现提示词字面量；
- **工具契约**：返回统一信封 `status: ok|error`，成功路径按产出完整度分级；不要用异常代替状态；
- **计算不进叙事层**：任何倍数、同比、TTM 都由确定性代码算，叙事只描述结论；
- **校验器是"检查而不是信任"**：输出 `valid` + `errors` + `warnings` + 可复核的重算值；
- **改哪一块读哪张卡**：`docs/development/cards/CARD-xx_*.md` 是契约，跨卡改动要写进被改那张卡的 §16。

## 常见改动入口

| 想做什么 | 改哪里 |
|---|---|
| 加一只股票（同时配同行） | `scripts/build_cn_universe.py` 的 `CURATED_UNIVERSE` + `src/cn/industries.py` 的 `_STOCK_INDUSTRY`（两处必须一致） |
| 换 / 加模型厂商 | `src/llms/model_registry.py` + `openai_compatible.py` 工厂 + `config.py` 登记 |
| 加财务指标 | `src/cn/normalization/metrics.py`（先看投影表）+ `src/cn/analysis/metrics.py` |
| 加报告校验规则 | `src/validation/report_validator.py` 或对应卡片的 `*_validator.py` |
| 加工作台页面 | 新建 `workbench/demo/<name>.py` 并在 `demo/__init__.py` 登记（不要动 `workbench.py` 既有页面） |
| 改对外契约 | `api.py` + `src/cn/workbench_service.py`（UI 与 API 共用同一服务层） |

更多细节见 [给接手者的文件导览](docs/PROJECT_FILE_GUIDE.md)。

## 提交与评审

- 提交信息用 `<type>: <一句话>` 开头（`feat` / `fix` / `docs` / `test` / `chore`），正文说明
  **为什么**、以及验证方式（跑了什么、读数是多少）；
- 一个提交只做一件事；跨卡改动拆开提交；
- 新增能力的 PR 请附：一条能复现的命令 + 一段真实输出（不要只贴结论）；
- 涉及数据口径、估值方法、Validator 规则的变化，请同时更新对应文档，否则会被要求补。

## 许可

贡献即同意以 Apache-2.0 授权。上游版权与许可信息见 [LICENSE](LICENSE) 与
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
