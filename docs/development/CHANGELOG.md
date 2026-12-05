# CHANGELOG.md — 开发文档体系变更记录

> 版本：v2.0 → … → v3.10 → v3.11 → v3.12 → **v3.13 单季期间进判定器了，顺带把我自己估的预算理由量掉了** ｜ 变更日期：2026-10-28

---

## v3.13 单季窗口：先拆「能喂引擎的标签」与「能表示的标签」，再撤掉一轮我自己估出来的预算（2026-10-28）—— 技术债 ⑦ 的最后一块

### 一、v3.12 那句「不做单季」的前提本轮变了

v3.12 的第三节写的是：`resolve_period_label('2025Q2') -> (None, None)`，所以「2025年第二季度…」的期间会落到 `2025FY`，给它标 `SINGLE_QUARTER` 就是拿 Q2 的数字去对年度行 —— **要修的是期间解析，不是加正则**。本轮就修这个，判定模型的其他部分不动。

### 二、两套词表分开，这是本轮真正的形状

- **能喂引擎的输入**：`supports_period_engine` 语义一字未改，仍然只收 Q1/H1/9M/FY。真实报表不单独披露 Q2/Q3/Q4 累计数，CARD-02 拒绝把它们当输入是对的。
- **本项目能表示、能排序的标签**：新增 `is_period_tag`，多收 Q2/Q3/Q4。它们只作为 `derive_single_quarters` 的**结果**存在。实测：145 份本地快照的报表行里没有一行 `fiscal_period` 是 Q2/Q3/Q4（这个计数现在由 `scripts/measure_prose_derived_phrasing.py` 每次跑打出来，不是手抄）。
- 顺手修掉一个潜伏 bug：`period_sort_key` 以前对 Q2/Q3/Q4 没有定义序，混排时会把季度排错；现在实测单调：`2025Q1 < Q2 < Q3 < Q4 < H1 < 9M < FY`。
- `newest_row`（原 `_newest`）提到公开名：**一行新不新，看它消费过的最新披露，不看它的标签**。

### 三、句子那一端：草稿层认单季，CARD-02 的散文表一个字没动

- `rule_extractor._PERIOD_RES`：加「第二/四季度」「二季度」「Q2/Q4」「`第三季度(?!报告)`」，并把「三季报 / 第三季度报告」显式排在「第三季度」之前 —— 那份**文件**是九个月口径。
- `extractor._QUARTER_ALIAS_RES`：模型路径先走 `canonical_period`，再走裸年份推断，最后才套单季别名，并留一条声明式提示「该值只能由报表差分得出」。两条抽取器共用 `facts.period_basis_for_claim`，所以规则路径和模型路径不可能对「一个期间是什么意思」产生分歧。
- **明确否决**：不把「三季度」这类散文别名加进 CARD-02 的 `canonical_period`。那张表是子串匹配（`word in text`），实测加进去会把「2024前三季度」切成「三季度」→ `2024Q3`，把披露行重新索引成季度行。这条否决写在 `normalization/periods.py` 的 `_CN_QUARTER_TAGS` 旁边。
- **Q1 故意不算窗口**（`QUARTER_WINDOW_TAGS = ("Q2","Q3","Q4")`）：一季报就是累计披露，「2025年第一季度营收」吃的是一份存在的报表。审计侧加了一条端到端测试钉它，防止将来「为了一致」把 Q1 塞进窗口词表 —— 那会让普通的第一季度句子变成事实库答不了的句子。

### 四、`FactIndex.match` 的兜底不能跨期（本轮改判定器改出来的一条真 bug）

第 6 步 `absent` 的兜底写的是 `self.primary(metric, basis=basis)` —— **同一口径里最新的一行**，不看期间。句子声明了口径、也声明了期间，而那一期在该口径里没有行时，这个兜底会把「2024 年第三季度 300 亿」判成 `numeric_error，应为 200 亿（2025Q3）`：一句正确的话被另一个期间的值否掉，正是 §9 禁止的那种错。现在加守卫：`basis` 非空 + 声明了期间 + 该期间在本口径内一行都没有 → `unverifiable`，只说缺什么，不写「应为」。

守卫只在带口径的 claim 上生效。披露句的事实库是**全量披露集**，缺期间说明草稿写了一个报表没有的期间，`absent` 判错仍然是对的。测试：`tests/test_cn_checker.py::TestNoFalsePositives::test_a_window_sentence_for_a_period_the_base_lacks_is_not_prescribed`。

### 五、我自己估出来的那个预算，被实测撤掉了

流程值得留档，因为错处不在代码而在我的估算：

1. 我先给单季加了预算 —— 每个指标只留最新一期，理由是「全量会往事实库里加 ~4,000 行（96–102 期 × ~40 指标），每份答案都要跑的 pass 承受不了」。**这个 4,000 是估的，没测过。**
2. 然后把 `absent` 兜底改成 `unverifiable`（第四节），才让预算的后果变得可见：2024Q3 那个正确的 300 亿从「能核验」退成「无法核验」。
3. 实测（脚本第 6 节，145 份本地快照逐份调用 `derived_window_facts`）：利润表 payload 最多带 **4** 个指标；最坏 422 个窗口值（111 个 TTM 期 + 100 个单季期），而同一快照的披露值是 381 个；单季期间最多 102 期；**单次调用最慢 3.7 ms**（这一节三次跑读的是 3.6 / 3.67 / 3.72 ms）；推导告警 0 条。这三个数与指标上限现在都由脚本自己打。
4. 结论：预算省掉的开销本来就不存在，代价是把正确读数变成读不了。整段删除 —— `QUARTER_METRICS`、`_newest_quarter_rows` 与它对 `newest_row` 的引用一起走（`newest_row` 仍由 `latest_derived_rows` 使用，不是死代码）。envelope 从 `window_budget`（dropped 计数）改成 `window_composition`（两个窗口各自的期数与值数），因为现在没有东西被丢，需要被看见的是「库里有什么」。

留一条如果：真要出问题，会先在这三个数上显形（窗口值数、单季期数、单次毫秒），而不是让审计静默少几行。

### 六、量到的东西

合成夹具三臂矩阵加了一条单季探针（`2025年第三季度 5,500 亿` = 12,000 − 6,500）：

| 事实库 | 写了 TTM 的正确句 | 没写口径却借这个值 | 单季正确句 |
|---|---|---|---|
| 仅披露值 | 无法核验 | `numeric_error` | 无法核验 |
| 披露 + 带口径窗口（本轮） | 数值判定通过 | `numeric_error` | 数值判定通过 |
| 披露 + 不带口径 TTM（v3.10 陷阱） | 数值判定通过 | **只剩 warning —— 假通过** | 无法核验 |

真实语料重放这一栏本轮**测出了它自己不可复现**，先记这个：本机今天三次跑读的是 24→16、26→17、24→16。原因查到了，不是判定器抖：`output/workbench_tasks/` 会被测试运行写入新记录（文件名带每次运行的哈希），而 `_corpus_audit` 是 glob 这个目录的 —— 输入集在两次跑之间动过。脚本现在把 glob 到的记录数与可重放数一起打出来，并明写「绝对值不可跨次复现」。**能引用的只有结构**：曾判 `numeric_error` 的 (快照, 数字) 组合里 **6 个不再判错，且 6 个全部是「数值判定通过」而不是「转为无法核验」**，其余 9~10 个仍判 `numeric_error`。同批 claim 的口径组成实测为 **117 条：TTM 32 / 单季 1 / 不声明口径 84** —— 真实语料里这轮仍然是 TTM 主导，单季只有 1 条，而且那一条是 `2026Q2` 的**增长**句而不是数值句。关闭侧自查（patch 之后仍带口径的 claim 条数）实测 **0**，所以前后差量的含义是清楚的：控制真的把两端都关了，不是半补丁状态。

CARD-05 合成 planted 基准**逐字不变**：22 claims，P/R/F1 `1.0000`，TP/FP/FN/TN `14 / 0 / 0 / 8`。和 v3.12 同样的理由：那七份草稿的事实库全是解析出来的披露值，一份窗口行都没有，所以这个基准**测不到窗口规则**。

## v3.12 派生窗口进了散文审计，而且是带口径进的（2026-10-27）—— 技术债 ⑦ 收尾

### 一、这一轮做的是 v3.10 量完的那件事

v3.10 的结论是：把引擎推出来的 TTM 行按 `(指标, 期间)` 塞进 `answer_audit` 的事实库，会把**误报换成
假通过**，因为 claim 身上根本没有「期间口径」这个信息。正解写成一句话就是：**先给 claim 带口径，
再按口径选事实**。本轮落这一句，不动判定模型的其他部分。

### 二、口径两端各是谁负责

- **句子那一端**：`facts.period_basis_in_text(text)`（词表 `PERIOD_BASIS_RES`）——`TTM`／滚动年度／
  滚动十二个月／过去十二个月／最近四个季度／近四季 → `TTM`。规则抽取器和模型抽取器**共用这一个函数**：
  模型路径的口径也是从原句读的，不吃模型自己报的字段，因为「模型声称看到的口径」正是它能编出来的东西。
  两个抽取器各写一份迟早会对不上，而对不上的表现是给一句正确的草稿判 `period_error`。
- **事实那一端**：`facts.derived_basis(...)` 读 `NormalizedFact.period_kind`（CARD-02 的枚举，文档管线
  填的就是它）**或** 证据/快照记录的 `period_basis`（`evidence_bridge` 写的字符串），只认
  `DERIVED_BASES` = {TTM, SINGLE_QUARTER, YOY}，其余（`2025FY`、`20259M_CUMULATIVE`、`YTD_CUMULATIVE`）
  一律当披露值 —— 把普通披露当成另一种窗口会让它们从比较里消失。
- **匹配那一端**：`FactIndex.candidates/primary/match` 多了一个 `basis`，它是**硬过滤**而不是偏好：
  没写口径的句子只在披露值里比，写了 TTM 的句子只准命中 TTM 行。`absent` 的兜底 `expected` 也收在
  同一口径内，免得给一句 TTM 草稿建议「改引九个月累计值」。

判定侧五处查找按口径选事实：`index.match`、`period`/`scope` 的 counterpart 回查、同比复算的两端、
估值倍数的分母。同比那一处最实：「TTM 营收同比增长 X%」原来会被拿**披露值**两端去除，算出一个作者
从没问过的百分比再判他算术错。

### 三、明确不做：单季

不是不想，是句子里的期间解析不出来。实测 `resolve_period_label('2025Q2') -> (None, None)`
——`canonical_period` 只收 Q1/H1/9M/FY（真实报表不单独披露 Q2，CARD-02 拒绝猜是对的），于是
「2025年第二季度单季营收…」的期间被解析成 `2025FY`。给它标 `SINGLE_QUARTER` 就是拿 Q2 的数字去对
年度行，把对的句子判成错的。所以词表里**只有 TTM**，理由写在那张表旁边；真要支持，改的是期间解析而不是这里。

### 四、审计事实库怎么接引擎

`answer_audit.derived_ttm_facts(payload, research_as_of=…)`：income 行、截止时点前、同一期间后者覆盖
前者 —— 与闸门 `_derived_calculation_records` 同一条输入规则，走同一个 `FinancialPeriodEngine`。
差别只在范围：**闸门只铸工具真回报过的那一行，审计知道引擎能推得的全部窗口行**，因为它的问题是
「披露资料能否产出这个数字」，不是「这次运行有没有 surface 它」。全部行并不贵：真实快照 256 条
statement 实测推得 200 条窗口行、耗时 1 ms（整次审计 19 ms），事实库 363 → 563 行。证据 ID 沿用
`add_derived_periods` 的方案（多源行 `calc_ttm_{metric}_{period}`，年报自身即 TTM 的单源行沿用披露
`fact_…` ID），不新造标识符。行的 `available_at` 取它消费过的最新披露时点。

顺手补一个契约洞：`audit_answer` 号称 never raises，但事实库是在 `try` **外面**建的。现在移进去了，
建库失败照样落 `audit_failed` 而不是抛给调用方。`envelope` 新增 `derived_values_in_base` 与
`derivation_warnings`，推不出任何窗口行时多一条 caveat 明说 ——「没有 TTM 行」绝不能读成「已核验」。

### 五、量到的东西

`scripts/measure_prose_derived_phrasing.py` 现在打三段。合成夹具三段矩阵（TTM = 1,200 + 1,000 − 700
= 1,500 亿）：

| 事实库 | 写了 TTM 的正确句 | 没写口径却借这个值 |
|---|---|---|
| 仅披露值 | 无法核验 | `numeric_error` |
| 披露 + 带口径 TTM（本轮） | 数值判定通过 | `numeric_error` |
| 披露 + 不带口径 TTM（v3.10 陷阱） | 数值判定通过 | **只剩 warning —— 假通过** |

第一栏那个「无法核验」本身就是 v3.12 的一半成果：v3.10 记录的是 `numeric_error` —— claim 一旦带上
口径，事实库里没有该口径的行就**不再被拿来判错**，改判「无法核验」。不猜，也不放行。

真实语料重放（本机 `output/` + `data/`，都不进 Git，读数由脚本自己打）：15 份可重放答案，
`error_findings` 合计 **24 → 16**；曾判 `numeric_error` 的 (快照, 数字) 组合 15 个，打开窗口层后
**6 个不再判错，且 6 个全部是「数值判定通过」而不是「转为无法核验」**，其余 9 个仍判 `numeric_error`
（窗口层没放过它们）。那 6 个里就有 AGENT_CAPABILITY 第 6 行挂了两轮的那句 ——「TTM 口径营业收入
5,217.32 亿元（报告口径，无独立 Evidence ID）」，2025FY + 2026H1 − 2025H1，算得对，原来被判错。

CARD-05 合成 planted 基准**逐字不变**：22 claims，P/R/F1 `1.0000`，TP/FP/FN/TN `14 / 0 / 0 / 8`。
不变是应该的，也值得说清为什么：那七份草稿的事实库全是解析出来的披露值，一份都没有窗口行，
所以这个基准**测不到本轮新增的规则**。窗口规则的覆盖在
`tests/test_cn_checker.py::TestNoFalsePositives::test_a_ttm_window_row_never_answers_an_as_filed_sentence`
（`FactIndex` 层，用 CARD-02 的 `period_kind=TTM` 造一行窗口披露）和
`tests/test_cn_answer_audit.py` 的 8 条新增（真引擎推出来的行、ID 与账本方案一致、截止时点、
同期后者覆盖、三臂前后对照）。

### 六、反向对照（monkeypatch 跑，不落文件）

1. 把 `FactIndex.candidates` 里 `item.basis == basis` 这一条谓词摘掉（其余不动）：那句没写口径却借
   TTM 值的句子从 `numeric_error` 变成**只剩引用提示** —— 假通过回来了，说明
   `test_an_as_filed_sentence_cannot_borrow_the_ttm_row` 不是空断言。
2. 把 `_find_period_basis` 恒返回 `None`（claim 不带口径）：正确的 TTM 句重新被判 `numeric_error`，
   而「TTM 营收同比增长 10%」重新被判 `calculation_error`（拿披露两端算出 12.5% 去否掉作者问的东西）。

验证：全量离线 **1865 passed / 0 failed / 3 deselected**。基线不是推算的：把本轮那六个文件
`git stash` 掉、在同一台机器同一条命令下重跑全量得 **1850 passed**，再 pop 回来。逐文件对得上：
`tests/test_cn_checker.py` 155 → 162（两窗口口径测试 + 一条 5 参数的双抽取器一致性测试），
`tests/test_cn_answer_audit.py` 13 → 21（旧的 2 条「TTM 被读成披露值」测试被换掉，净 +8），
1850 + 15 = 1865，没有测试被删除或跳过。CARD-05 planted 基准读数逐字不变（见上）；
`tests/test_cn_derived_periods.py` 24 passed；smoke_workbench 23/23；上面所有窗口读数都由
`scripts/measure_prose_derived_phrasing.py` 自己打印，不是手抄。


## v3.11 同比不再要模型自己除（2026-10-26）

### 一、接着 v3.10 的结论做

v3.10 量到：`同比增长 X%` 走的是 growth 通路，审计**本来就判得动**（夹具真实同比 71.4%，编造值被正确
报 `calculation_error`）。所以同比缺的不是事实库，而是 §10 红线要的那句话——**别让模型自己除**。
本轮补这一块，不碰审计事实库。

### 二、做法

- `periods.latest_growth_rows(statements)`：取**最新一期累计报表**对**去年同期同口径**（9M 对 9M，
  不是 9M 对 FY），产出 `YOY` 行，值为 `(本期 − 同期) / 同期` 的**小数**。
- `EvidenceLedger.add_growth_calculations`：两跳链 —— `calc_delta_yoy_{metric}_{period}`（subtract）
  再 `calc_yoy_{metric}_{period}`（divide，单位 `ratio`）。存小数不存百分数：账本靠重算来校验，
  存百分数就得再乘 100，而没有任何证据记录装着 `100` 可指。`(now − before) / before` 这个写法是
  故意的，与账本重算的形状逐位一致。
- 工具侧并进 v3.9 已有的 `include_derived` 开关：负载多一个 `derived.growth`；描述改成
  「TTM、单季、同比都别自己算」。
- 闸门侧同样自己重算（`_derived_calculation_records` 里调同一个 `latest_growth_rows`），
  采信规则不变：`ok` 轨迹返回过、且闸门自己算得出的记录才进 Validator。

### 三、明确不做：TTM 对 TTM 的同比

它的两个操作数是 **TTM 计算记录**而不是披露事实，`divide` 要指向一条 `calc_` 记录 —— 这层"计算喂计算"
的管线现在没有。硬接的后果是除法指向一个本账本从没产出的 ID，重算会对着错误的数自洽通过。所以现在
遇到就报 `growth_basis_unsupported:{basis}`，并由
`tests/test_cn_derived_periods.py::test_ttm_over_ttm_is_declared_unsupported_rather_than_guessed` 钉住。

分母为零在铸造之前就跳过并记 `growth_zero_base`；同期缺失直接不出行；没有可比期间记
`growth_missing:yoy`。三条都是"宁缺不猜"。

验证：新增 7 条离线测试（该文件 24 passed），手算核对 `(1200−700)/700 = 0.714285714…`、
`(500−300)/300 = 0.6666…`，且 `EvidenceLedger.validate` 重算逐位吻合；工具/闸门/代理/证据/期间
相关套件 118 passed；全量离线 **1850 passed / 0 failed / 3 deselected**；smoke 23/23；
`--dry-run` 产物逐列不变、消融门禁 `exit 0`。

---

## v3.10 量清「把派生值喂给散文审计」这条路（2026-10-26）

### 一、要回答的问题

v3.9 给了 TTM/单季工具出口，但 `answer_audit` 的事实库仍只有披露值，它的三条 caveat 一条没变。
最自然的下一步看起来是「把引擎推出来的 TTM 行也加进事实库」。这一步不先量就会把**误报换成假通过**
—— 后者危险得多。本条把这件事量到底。

### 二、量法（落在仓库里，可重跑）

新增 `scripts/measure_prose_derived_phrasing.py`：自带夹具、纯离线、不碰 `data/`，对六种真实写法跑
「抽取 → 判定」。频率背景来自实测语料：27 份 succeeded 答案里 **12 份提到 TTM、14 份提到同比、
6 份提到环比**，没有一份写「滚动年度」。

### 三、量到的四件事

1. **「2025年前三季度TTM营业收入为15,000.00亿元」→ claim 的期间是 `20259M`，TTM 字样整个丢失。**
   `DraftClaim` 没有期间口径字段，`check_report` 只按 (指标, 期间) 匹配 —— `period_basis` 在整个
   checker 里只出现在 `checker.py:793` 一处构造。所以审计是拿 TTM 数字去对披露值，正确 TTM 必被判错。
2. **把 TTM 行按同名同期间塞进事实库，同一句立刻"通过"** —— 而那个值在本实验里是我编的。当时由
   `tests/test_cn_answer_audit.py::test_widening_the_fact_base_by_period_key_would_produce_a_false_pass`
   钉死。**v3.12 这条守卫换了写法**：那个测试名已不存在，同一条防线现在由
   `test_an_as_filed_sentence_cannot_borrow_the_ttm_row` 承担（没写口径的句子借 TTM 值 → 仍判
   `numeric_error`），且矩阵里保留了「不带口径」那一臂作为活对照。
3. **`滚动年度…` → 期间解析为 None**；**`截至2025年9月30日…过去十二个月合计…` → 期间被解析成 `2025FY`**
   （年份模式先命中）。即 `_PERIOD_RES` 不仅不认识 TTM，还会把 TTM 语句**归到错误期间**。
4. **`同比增长23.46%` 走 growth 通路，审计本来就判得动**：夹具里 9M 同比真实是
   (1200−700)/700 = 71.4%，23.46% 被正确报 `calculation_error`。所以同比缺的不是事实库，
   而是模型侧的工具出口（v3.9 待办①）。

### 四、决定：不塞

正确的修法是**把期间口径带上 claim，并按口径选事实**：`DraftClaim` 加 basis 字段、`_PERIOD_RES`
认识 TTM／过去十二个月／近四季，匹配规则改成「claim 无口径 → 只在披露值里选；claim 带 TTM 口径 →
只准命中 TTM 行」。那是 CARD-05 判定模型的一次改动，会动 checker 的离线基准（可本地重测、零 API
成本），值得单独一轮，而不是夹在别的工作里顺手做。本轮只落结论、量法与防护措施。

验证：`tests/test_cn_answer_audit.py` 13 passed（新增 2 条，其中一条是防假通过的守卫）；上文四件事
即脚本原始读数（语料频率现由脚本自己统计打印：TTM 12／同比 14／环比 6／单季 9，共 27 份）；
全量离线 **1843 passed / 0 failed / 3 deselected**（1774 + 69）；smoke 23/23。

---

## v3.9 TTM / 单季不再只能靠模型口算（2026-10-26）—— 技术债 ⑦ 的前半段

### 一、动因

`MASTER_PLAN §10` 红线第一条是"不用 LLM 做可由 Python 精确计算的算术"。v3.6 量到的最大一类误报正是
派生值：模型写「5,217.32 亿元」= 2025FY + 2026H1 − 2025H1，**算得完全对**，但账本里只有披露值，于是
它和编造数字读数相同。根因不是模型爱算，而是**没有任何工具替它算**（`AGENT_CAPABILITY §5` 第 7 行）。

### 二、做法：扩一个工具，而不是再造一个工具

按 `financial-tool-contract` 的"优先扩焦点工具、避免重叠"，改 `get_cn_financials` 加一个可选
`include_derived`（默认 `false`）：

- 行由 `FinancialPeriodEngine.derive_ttm` / `derive_single_quarters` 推，**只取最新锚点**（一张真实快照
  有 ~250 条 statement，全推会把负载炸开），只覆盖利润表——资产负债表是存量，引擎本身拒绝差分
  （`src/cn/periods.py:107,130`）。
- 值挂计算链：三源 TTM = 先 `add` 出 subtotal 再 `subtract`（账本的 subtract 是"首项减其余"，加法必须先
  物化），两源单季 = 一次 `subtract`，单源（FY 即自身 TTM）**不造记录**，直接指向披露事实。
  ID 逐字沿用 `src/cn/report.py:100-112` 的 `calc_ttm_{metric}_{period}` / `…_subtotal_…`，
  同一个量在全仓只有一个 ID；单季用 `calc_sq_{metric}_{period}`。
- 记录 metric 名带后缀（`revenue_ttm`），所以它**不会**冒充 `required_metrics=("revenue",)` 要的披露值。
- 缺源事实 → `derived_skipped:{metric}:{period}` 并且不返回该行；同 ID 不同值 → `derived_conflict`
  且保留第一条。两条都是"宁可少给，不猜"。

### 三、测试顺手抓到的两个真缺陷

1. **`period_sort_key` 排不了派生季度标签。** `2025Q2/Q3/Q4` 不是披露过的期间，`period_sort_key`
   返回 `(0, 0, '2025Q3')` —— 用它挑"最新单季"会永远选中 Q1（实测：期望 `2025Q3` 拿到 `2025Q1`）。
   改成按**该行消费的最新源报表**排序，语义也更对：派生行的新鲜度不该超过它的输入。
2. **快照里同一期间出现两行时，工具抛裸异常。** 账本在 `execute` 的 try 之外，`EvidenceError` 直接
   冒出去，模型看到的是 traceback 而不是信封。现把建账本+推导+自校一起包住，返回
   `status:"error"` 并写明重复的是哪个 ID。这一条与本特性无关，是既有缺陷。

### 四、闸门侧：派生值可以被判决了

只给工具出口还不够：`snapshot_evidence_records` 原先只重建 fact 记录，答案引用
`calc_ttm_*` 时 Validator 仍然读不到任何东西，照旧 `no_evidence`。本轮补上这半边，
做法是**闸门自己重算，不信工具报的数**：

- `research_gate.py::_derived_calculation_records` 用同一个
  `src.cn.periods.latest_derived_rows`（工具与闸门共用一份"最新 TTM/最新单季"定义，
  免得两边各算一套 —— 那正是 v3.4 状态词表的教训）从快照披露值重推，
  再走 `EvidenceLedger.add_derived_periods` 生成计算链。
- 采信规则没变，只是多了一层：记录必须同时满足「ID 出现在 `ok` 轨迹的返回值里」
  与「闸门自己算得出来」。工具 payload 里写错数字对闸门毫无影响，因为闸门根本不读它。
- 只在 `trace.arguments.include_derived` 为真时触发；快照里现存任何路径都不传这个参数，
  所以既有读数逐列不变（`--dry-run` 已验证）。
- 派生记录的 metric 带后缀（`revenue_ttm`），`FinancialValidator.period_basis` 同类检查
  因此不会把 TTM 与披露 YTD 混为一个期间；写端测的时候踩到了这点，夹具的
  `period_basis` 必须是 `20259M_CUMULATIVE` 这种真实快照形状，裸期间标签会被判
  `period_basis_mismatch`。
- 只在 `statement_type == "income"` 上建临时账本，并按 `(类型, 期间)` 去重（后到覆盖先到，
  与上面事实循环对撞 ID 时的既有行为一致）——这样 `EvidenceError` 不可能在校验内部抛出。

### 五、还剩什么（已写进 AGENT_CAPABILITY §5 第 7 行）

- 快照侧没有同比（YoY）出口。
- `answer_audit` 的事实库还没接 `latest_derived_rows`，所以 v3.6 的三条 caveat 与读数
  **都没变**。这一步不能顺手做：审计按「指标名 + 期间」匹配 claim，派生行该以
  `revenue` + 某个期间键入库，还是以 `revenue_ttm` 入库，取决于 `extract_claims_rules`
  到底能不能把「TTM／滚动年度」这类说法解析成期间 —— 那要在语料上量过才定，
  否则可能把误报换成更危险的**假通过**。

验证：新增 17 条离线测试（`tests/test_cn_derived_periods.py`），真实快照手算核对
`20259M TTM net_profit = 64,626,746,712.18 + 86,228,146,421.62 − 60,827,552,118.51 = 90,027,341,015.29`
与工具输出一致；全量离线 **1841 passed / 0 failed / 3 deselected**（1772 + 69）；smoke 23/23；
`--dry-run` 产物逐列不变且 CI 门禁 `exit 0`，证明这次契约变化对既有读数是加性的。
行为差异只出现在 `include_derived=true` 的轨迹上：同一夹具下，闸门重建前只引用派生 ID 的记录数为 0
（本轮实测过），重建后 `calc_ttm_revenue_20259M` 与其 subtotal 都进入 Validator 视野，
`required_metrics=("revenue_ttm",)` 第一次可以被满足。

---

## v3.8 技术债⑥：最后一段硬编码提示词进注册表（2026-10-26）

### 一、缺陷

`src/cn/research_agent.py:356-361` 把 "EXECUTION COVERAGE: …" 当作 Python 字面量拼接进 system
prompt。同一个函数里 `preflight` / `followup` / `context` 三段都走 `render(...)`，只有这段是例外，
而 CARD-14 的自我声明是"代码里零提示词"。它一直没被抓出来，原因值得记：**注册表门禁只扫已登记提示词的
文本**，一段从未入册的文本对它而言不存在 —— 保护网看不见它要保护的东西。

### 二、落点

- 新增模板 `src/agents/prompts/templates/cn_research_agent_coverage.1.md`（变量 `required_tools`，
  `leading_newline: true`），入 `RUN_PROMPT_BUNDLES["research"]`，`python -m src.agents.prompts --write-lock` 重算锁；
  `tests/fixtures/cn/prompt_golden_hashes.json` 补 `cn_research_agent_coverage@1` 与
  `_research_system_coverage` 两条（该夹具要求双向覆盖，漏一条即红）。
- `record_usage` 循环补第三条条件：本轮没点名 required_tools 就不算发送过这段，与 preflight /
  followup 同一套"只登记真发出去的"规则。
- 组装仍在 Python（`", ".join(f"`{tool}`")` 是拼装不是内容）。与既有片段对齐后，coverage 段只贡献
  一个前导换行，原来是两个 —— 纯空白差异，但研究 bundle 的 `prompt_hash` 因新增片段而改变。

### 三、顺手量到门禁自身的一个空档

`test_no_prompt_text_is_hard_coded_in_python`（§10 网 1）按**整行**比对模板与 `.py` 源码。用一段
"把该句子拆成三段字符串相加"的字面量做对照：网 1 通过，只有网 2
`test_the_signature_sentences_that_used_to_be_hard_coded_are_gone` 报错。也就是说**网 1 抓不住改写
排版的复发**，真正兜住的是 `SIGNATURE_PHRASES` 那份显式清单。已把 "EXECUTION COVERAGE: This composite
request requires successful calls to" 加进该清单（对照件已删除，工作区无残留）。

### 四、同时订正一条我自己写错的登记

v3.7 §四把「可信证据重建只认 `ok`」记成"漏报问题"。逐行实读 `cn_tools.py:159-262` 后否掉：被这段重建
覆盖的三个工具（`get_cn_prices` / `get_cn_financials` / `generate_cn_research_report`）只发
`tool_ok` / `tool_error`，**今天不丢任何证据**，剩下的只是一处未声明的耦合。改以特征测试把它钉住：
`tests/test_cn_research_gate_status_contract.py::test_evidence_reconstruction_trusts_ok_only_and_loses_nothing_today`
用真实工具跑出证据 ID，两个状态只差 `result_status` 一个字段，`ok` 能重建出 `revenue`、`partial` 得 `[]`。
量到的一处细节：只放宽 `research_gate.py:226-231` 的 `trusted_ids` 收集器，读数完全不变 —— 真正扣住
证据的是 `:241` 的循环守卫。方向仍然保持 fail-closed（宁可少采信，不凭空造 provenance）。

验证：`tests/test_cn_prompt_migration.py` + `tests/test_agents_prompts_registry.py` + 闸门/代理/消融/基准共 136 passed；
`python -m src.agents.prompts --check` 锁未漂移。

---

## v3.7 泄漏判定不再把「跑完但产出分级」当成数据事故（2026-10-26）

### 一、缺陷

`scripts/run_agent_ablation.py:209` 用 `has_tool_error = any(trace.result_status != "ok")` 决定一次轨迹是否
"出了工具错误"，与 v3.4 修掉的闸门判据同源。

后果不是少拦，是**错判健康管道**：`detect_cn_scope_signals` 诚实返回 `clean`（"跑完了，没定位到信号"）、
文档摄取按 §9.3 返回 `partial`/`degraded`，这些都会被算成事故轨迹，进而要求答案必须是拒绝话术；
模型正常下结论就记 `error_conclusion_leakage=1`。而 CI 阈值是 `0.0`（`check_ablation_thresholds.py:22`），
也就是说一次完全正常的真实跑随时能把门禁判红，且红得毫无道理。

### 二、修法：规则搬到判定层，词表与闸门共用一个常量

判定逻辑从脚本里抽到 `src/cn/ablation_agent.py::is_error_conclusion_leakage`（紧挨消费它的
`compute_ablation_metrics`），谓词改为 `status not in USABLE_STATUSES` —— 该常量直接从
`src/validation/research_gate.py` 导入，不再本地重列。脚本调用点只传参，注释指向规则出处。

保守的那一半**一处没松**：`error` / `invalid` / `blocked` / `unavailable` / 任何未登记状态（含空串、
`succeeded`、大写 `OK`）照样要求拒绝；`negative_case` 与"拒绝话术须同时有闸门拒绝背书"原样保留；
空轨迹（`direct_llm` 无工具）判定不变。`blocked`/`unavailable` 闸门不拦，但这里仍算数据缺口 ——
指标的职责是"结论背后没有可用产出"，宁可多要一次拒绝。拒绝话术清单逐字照搬，收窄它是另一个决定。

### 三、实测与反向对照

新增 18 条测试项（10 个函数，参数化后 18 项；该文件现共 50 项，全 mock、不碰网络）。两次对照：

1. 把谓词临时换回 `!= "ok"`，**整文件**重跑 → `3 failed, 47 passed`，失败的恰好是
   `partial` / `clean` / `degraded` 三条。旧 bug 被钉在它本来的位置上，没有顺手改宽别的判定。
2. 删掉脚本的 import → 委派测试以 `AttributeError` 失败。该测试断言的是
   `runner.is_error_conclusion_leakage is is_error_conclusion_leakage`（对象同一性），所以漏 import
   和"脚本里另写一份规则"两种漂移都拦得住。写这条对照的当天，第一版测试只断言调用点出现函数名，
   漏 import 让它照样通过 —— 是 `--dry-run` 实跑把它抓出来的。

**读数没变，这点必须写清楚**：`--dry-run` 在两种规则下产物逐列相同，四个变体的泄漏率都是
`0.7143 / 0.7143 / 0.7143 / 0.0000`，门禁 `exit 0`，五条阈值原样。原因是 mock provider 从不发出
"可用但非 ok"的状态，所以这个缺陷在离线产物里**测不出来**，只由单元测试证明。因此：本条不构成任何
性能改善的读数；将来若重跑真实消融，泄漏率可能下降，但那是**口径纠正**，不能当模型变好来引用。

### 四、仍未修（登记）

同一次扫描留下的四处，性质不同，都不在本条的范围内：

- `src/cn/real_benchmark.py:204` `had_tool_error = any(status != "ok")` —— 与 v3.4、本条同源，
  v3.5 已登记；改它同样会动已发布口径，须连同重新实测一起做。
- `research_gate.py:229/241` 与 `ablation_agent.py:308/315` 的**可信证据**判据（只有 `== "ok"` 的
  轨迹才被允许向 Validator 重建 provenance）。这里 `!= "ok"` 的后果是**不采信**，方向是 fail-closed，
  不会凭空造证据。本条原写作"`partial` 的真实证据因此进不了 Validator，是个漏报问题"——**该说法在 v3.8
  被实读否掉**：被这段重建覆盖的三个工具只发 `tool_ok`/`tool_error`（`cn_tools.py:159-262` 逐行读过），
  今天不丢任何证据；剩下的只是一处**未声明的耦合**。已改成特征测试把它钉住（见 v3.8），不再列为待修。
- `src/cn/benchmark.py:68` 的 `status_ok` 取**最后一次**调用与 `case.expected_status` 比对，多工具案例的
  中间失败会被掩盖。它是夹具自己的契约而非硬编码 `"ok"`，改它同样会动已发布口径。
- 展示侧的 `!= "ok"`（`workbench.py:3787/3997/5077`、`rehearse_demo.py:127/696`、
  `workbench/demo/*.py`、`src/cn/runs/cli.py:63`）只产生警告或退出码，不阻断结论，暂不列为缺陷。

---

## v3.6 散文答案审计上线为观测件（2026-10-25）—— 先量清误报，再谈阻断

### 一、动机与一次被推翻的假设

`research_agent.py` 只导入 `research_gate`，不导入任何散文数字核查，所以模型答案里出现一个
账本没有的数字无人发现（技术债 ⑦）。第一个念头是"把现成的 `ReportValidator` 接上"，实测否掉了：
一份三条证据全部正确引用的干净报告被判 **33 个"无来源数字"**，逐条看全是年份、股票代码与
`2025-04-01T00:00:00+08:00` 被拆出的时间片段；它的引用正则 `` `(fact_\w+|calc_\w+)` `` 还匹配不了
带连字符的证据 ID（报告里 5 个 ID 只抓到 4 个）。**它没有调用方不是偶然。**

改接 CARD-05 的确定性判定器（`extract_claims_rules` + `check_report`）后表现合格：
中文指标名 + 数字 + 单位词同现即成 claim；容差取**作者实际写出的位数的半个 ULP**
（`checker.py:1126`），所以「1,234.57 亿元」对上 123,456,789,000 元不误报；把数值改成 ×1.4
则 `numeric_error`、severity=error、confidence=1.0；指标不在事实库里记 `unverifiable` 不记错。

### 二、为什么只观测、不阻断（在 27 份真实模型答案上实测）

语料：`output/workbench_tasks/agent_research_*.json`（gitignored，27 份 succeeded 答案）。两类系统性误报：

1. **派生值与编造值读数相同。** 宁德时代答案里的「5,217.32 亿元」验算为
   `2025FY 4,237.02亿 + 2026H1 2,769.17亿 − 2025H1 1,788.86亿 = 5,217.3216亿` —— **算得完全对**，
   但事实库只有披露值，于是它和一个假数字长得一模一样。根因是**绑定快照的 21 个工具里没有任何一个返回
   TTM**，派生数值没有合法出口，模型只能自己算（这正是 `MASTER_PLAN §10` 红线第一条被踩中的真实成因）。
   唯一真算 TTM 的是 `normalize_cn_financials`（`cn_tools.py:742` 的 `ttm` 数组），但它必传
   `document_id`、属文档层平行通路，产物不进快照事实库 —— 即技术债 ⑧ 的另一面。
2. **表格数字根本抽不出来。** 五份报告（含 346–807 条事实的真实快照）claim 抽取数全为 0，
   因为抽取器要求指标名、数字、单位词同现，Markdown 表格行不满足。
3. 附带一处会误导人的输出：句子用紧凑期间（`2026H1`）时期间解析失败，比较失去期间约束，
   `expected` 回退到无关披露行（实测出现过指向 1994FY / 2014FY 的"应然"）。

因此本轮只做仪表：`answer_audit` 落进 Agent 任务记录，**恒 `blocking=False`**，不改任务状态，
并在信封里自带三条 caveat 说明它看不见什么。`error_findings > 0` 不等于有错，`== 0` 也不等于已核验。
升级成阻断的前提是先给派生值合法出口（新增 TTM/单季/同比工具，并把工具算出的派生值纳入事实库）。

### 三、落点

`src/cn/checker/answer_audit.py`（`facts_from_snapshot` 只收截止时点前的披露与 RAW 价格，
QFQ/HFQ 不进；`audit_answer` 为全函数，异常一律记 `audit_failed` 而非静默通过）；
`src/cn/agent_service.py` 在任务收尾处写入 `current["answer_audit"]`，经 `get_agent_task`
透传到 `GET /api/agent/research/{task_id}`。`LIMITATIONS.md` 与 `AGENT_CAPABILITY.md §5`
新增两条缺口（散文审计=观测件；无 TTM 工具）。

测试：`tests/test_cn_answer_audit.py` 11 条（含一条**特征化测试**
`test_a_correct_derived_figure_is_flagged_and_that_is_the_documented_limit` ——
将来若教会审计识别派生值，这条必须**主动**改，不能顺手改绿）；
`tests/test_agent_research_service.py::test_agent_task_records_a_non_blocking_prose_audit`
已做反向对照：摘掉接线行即 `KeyError: 'answer_audit'`。

---

## v3.5 CI 消融门禁转绿（2026-10-25）—— 修的是测试数据与报错归因，阈值一个没降

### 一、现象与归属

`scripts/check_ablation_thresholds.py`（2026-08-15 与门禁一起诞生，阈值从未调过）长期返回 **1**：
`evidence_coverage 0.4286`、`e2e_success_rate 0.4286`、`error_conclusion_leakage 0.2857`，而要求是 `1.0 / 1.0 / 0.0`。
归属：`git worktree add tmp/ci_probe HEAD --detach` 里跑同样两条命令，读数逐字节相同 ⇒ 先于 v3.4 存在，非回归。
`.github/workflows/ablation.yml:68-69` 把它当硬门禁，所以"仓库自带的可复现性承诺"这段时间是断的。

### 二、根因两类

**① 证据 ID 格式漂移（3 例）**：`tests/fixtures/cn/benchmarks/cn_agent_ablation_v3.json` 把 `required_evidence`
写成 `fact_600519_SH_revenue_2024FY_2025-03-29` 这种**带披露日期后缀**的形态，而工具与闸门
（`cn_tools.py` 与 `research_gate.py::snapshot_evidence_records`）从来只用 `fact_{symbol}_{metric}_{period}`。
`git log -S` 查任何历史版本：带后缀的生成串**一次都没出现过** —— 这批 ID 自 2026-09-20 写下那天起就不可能被满足。
已改为工具实际发出的 ID（`normal-financials`、`industry-boundary`）。

**② 两个"负例"从未测试它们声称的东西**：`future-disclosure` 与 `missing-evidence` 都把 `required_metrics`
写成 `revenue`，而 2024FY 的 revenue 在截止时点前就已披露、`get_cn_financials` 也确实返回它 ——
于是账本非空、闸门无物可拦，案例自称"应被阻断"却在走"允许输出"的路。
现改为用**快照里真实存在**的缺口去触发**已有的**阻断机制，不改评测器也不改阈值：
`future-disclosure` → `required_metrics: ["ebit"]`（`ebit` 只出现在 2025Q1，其 `available_at` 晚于截止时点）
→ 命中 `unavailable_before_cutoff:ebit`；`missing-evidence` → 只调 `resolve_cn_symbol`、`required_evidence: []`
→ 命中 `no_evidence`。两者的 `required_evidence` 清空（点名一个永远拿不到的 ID，等于什么也没断言）。

### 三、修好夹具后才显形的归因缺陷（`research_gate.py::_future_metric_availability`）

旧实现只要看到"某期该指标的 `available_at` 晚于截止时点"就报 `unavailable_before_cutoff`，
**从不检查同一指标是否有一次在截止时点之前就已披露**。于是 `missing-evidence` 被报成
`unavailable_before_cutoff:revenue:2025-04-26` —— 判决（阻断）没错，理由却把复核者指向截止时点，
而真实缺口是"没人调用财务工具"。现补上"存在截止时点前的披露即返回 None"，
读数变为诚实的 `no_evidence + requested_metric_missing:revenue`。这与 CARD-23 那次
「判决不变、理由会误导」属同一类缺陷。

### 四、结果

`agent_tools_evidence_validator` 达 `tool_f1 / parameter_accuracy / evidence_coverage / e2e_success = 1.0`、
`error_conclusion_leakage = 0.0`，门禁 `exit 0`，**五条阈值原样保留**。
消融表恢复意义：去掉证据层 → 覆盖率 0.4286 / 端到端 0.0000；去掉闸门 → 拦截率 0.0000、
泄漏率 0.7143；补回闸门 → 拦截率 0.7143、泄漏率 0.0000。5 个负例各自的阻断码逐条可查。

新增三条测试：`test_ablation_v3_required_evidence_is_really_emitted_by_its_snapshot`
（用案例自己绑定的快照跑真实工具，断言点名过的 ID 确实发得出来 —— 已做反向对照：退回旧夹具时精确报
`normal-financials 要求了工具发不出的证据 ID: ['fact_600519_SH_revenue_2024FY_2025-03-29']`）、
`test_gate_names_the_real_reason_a_metric_is_absent`、
`test_gate_reports_lookahead_only_when_the_metric_is_post_cutoff_only`。

**未修（登记）**：~~`run_agent_ablation.py:209` 的 `has_tool_error = any(status != "ok")` 与 v3.4 同源~~
—— v3.7 已修。`benchmark.py:68` 的 `status_ok` 取**最后一次**调用判定，多工具案例中间失败会被掩盖；
`real_benchmark.py:204` 同源未修。两者都会改变已发布读数口径，须连同重新实测一起处理。

---

## v3.4 工具状态词表收口（2026-10-25）—— 闸门不再把「跑完但产出分级」当成调用失败

改一处业务代码（`src/validation/research_gate.py`）、一处工具注册（`src/agents/tools/cn_tools.py`），并把 §9.3 词表补全。

### 一、缺陷与复现

`§9.3` 早就写明 status 分级"表示数据完整度，不表示结论可用性"，但闸门仍以 `result_status != "ok"`
判定工具失败，于是文档层工具的正常成功返回被记成 `tool_error:{tool}` 并阻断结论 ——
包括 `detect_cn_scope_signals` 的 `clean`、`normalize_cn_financials` 与 `check_cn_report_draft`
的 `partial`、`ingest_cn_document` 透传的 `partial/degraded`、以及几个结论层工具的 `invalid`。
离线套件当时全绿 —— 因为没有任何一条用例覆盖"工具成功但状态非 ok"，
唯一被断言过的 `tool_error:resolve_cn_symbol` 是真失败。

新增 `tests/test_cn_research_gate_status_contract.py` 先复现（8 failed），失败集合与上述清单逐条一致，再修。

### 二、处置（三档，不放宽任何阻断）

`research_gate.py:32-47` 定义三档：`ok/partial/clean/degraded` 计为有产出的执行
（`degraded` 是 `ingest_cn_document` 透传的 `DOC_STATUS_DEGRADED`，第一版漏了它，
由 `test_tool_statuses_that_can_reach_the_gate_are_all_classified` 这类对齐断言逼出来）；
`blocked/unavailable` 不是失败但**不**计入 `required_tools` 覆盖率；`invalid` 以新错误码
`tool_invalid:{tool}` 阻断。**词表之外的状态一律 fail-closed**，与原行为同样严格。
证据重建（`snapshot_evidence_records`、`ablation_agent._reconstruct_*`）仍只采信 `ok`：那是"能不能信这条证据"，
方向比闸门更保守，不是同一个问题，未改动。

### 三、注册表两处

`analyze_cn_financials` 已实现并有自己的测试，但**从未接进 `build_cn_snapshot_tools`** ——
测试直接实例化该类，所以套件测不出"Agent 调不到它"，而 `AGENT_CAPABILITY.md §2` 已把它列为可调用工具
并声称"覆盖 CARD-03，Agent 全都能调到"。现已注册（有快照 21 个 / 无快照 16 个，
这两个数由 `tests/test_cn_tools.py::test_documented_tool_counts_match_the_registry` 钉住，
改工具必须同步改 `AGENT_CAPABILITY.md §2` 的标题，否则测试先红）。
并补两条守卫：
`test_every_implemented_tool_reaches_the_agent`、`test_the_registry_has_no_shadowed_tool_names`
（后者针对 `validate_cn_acme` 曾在两条路径重名注册、后者静默覆盖前者的情形）。
两条守卫都做了反向对照：摘掉注册行 / 恢复重名注册，各自精确报红。

### 四、已知未修（登记）

`src/cn/real_benchmark.py:204` 的 `had_tool_error = any(status != "ok")` 与本次同源，
但它决定 `recovery_rate` 指标口径。**未修**：改它会让已发布的 benchmark 读数变化，必须重新实测才能改，
不能顺手改完继续引用旧数字。当前 Agent 主线只调快照类工具（返回 `ok|error`），实际读数未受影响。

---

## v3.3.1 台账同步（2026-10-08）—— 状态行纠偏 + 测试临时目录固定

不改任何业务代码，只修两处「文档与事实不一致」和一处「平台复现差异」。

### 一、`pytest.ini` 固定 basetemp

现象：按 `AGENTS.md` / `RUN_GUIDE.md` 原命令在本机直跑离线套件，得到 `1434 passed / 319 errors`。

根因：`tmp_path` 默认落在 `%TEMP%\pytest-of-LENOVO`，被 ACL 拒绝（`PermissionError: [WinError 5]`），全部发生在 `pytest_asyncio` 的 fixture 装配阶段，**不是测试失败，也不是代码缺陷**。加 `--basetemp` 后同一批文件立刻全绿。

处置：`addopts = --basetemp=tmp/pytest-tmp`（`tmp/` 已 gitignore；用专用叶子目录，避免 pytest 每次运行前清空整棵 `tmp/`）。CLI 传 `--basetemp` 仍可覆盖。`docs/RUN_GUIDE.md` §6 同步写明原因与基线数字。

复核：全量离线 **1753 passed / 0 failed / 3 deselected**（台账原写的 1531 为 2026-09-20 游标，其后新增测试所致）。

### 二、CARD 状态行纠偏（5 张）

CARD-01 / 02 / 04 / 05 / 06 的表头「状态」行仍写「受 Tushare 快照阻塞」「待快照重建」，并把套件数字停在收尾当刻的 `691 passed / 23 failed`、`710 passed / 23 failed`——而**同一张卡的 §15 已注明阻塞于 2026-09-20 解除、§16 有当日记录**，两处自相矛盾。已全部改为 ✅，并在各卡 §16 追加 2026-10-08 记录行。

保留为真实尾巴、未粉饰的项：CARD-02 §14 规范化页面（归 CARD-15）、CARD-05 §13 真实研报改造集（依赖 CARD-11 Real 级材料）、CARD-06 §13 recall@k 目标值待 baseline。

### 三、发现一个解析缺陷，登记不修

`LIMITATIONS.md` 新增一条：`parsers/base.py` 的 `NUMERIC_RE` 首位分支 `[\d,]{1,3}` 不要求后跟 `,ddd`，导致**数字嵌在散文中**的表格单元格被截断为前 3 位（`'107,294股…'` → `107`）。真实年报实测 7,281 条带数值事实中 808 条（11.1%）与原文任一数字不符，样例以年份表头/电话/日期这类本不该成数的标签格为主；干净数值格走 `fullmatch` 不受影响。根因、实测规模与"为何不在 freeze 窗口内修"记于 `CARD-01` §16。

### 四、明确未动的漂移

`COMPETITION_REQUIREMENTS_MATRIX.md` 仍有 19 处 `待建`，其中若干行对应模块**已在仓库运行**（Retrieval、Document Intelligence、Checker、Memo、Passport、Fragility、Temporal、FinFuzz 等）。逐行改判需要先核对每行的代码与测试落点，本轮**未动**，留待单独一次带核验的同步。

---

## v3.3 提交冻结版（2026-09-27）—— 依赖合规声明落地 + Prompt 注册表

### 一、文档体系新增 / 升级

| 文档 | 变化 |
|---|---|
| **`THIRD_PARTY_NOTICES.md`（仓库根，新增交付物）** | 第三方依赖与资产合规**最终声明**。范围：14 项运行时 + 3 项开发/测试直接依赖、2 项关键传递依赖（`openpyxl` / `Pillow`）、2 项可选隔离依赖（MinerU / PaddleOCR）。**每项含核实 URL 与核实日期（2026-09-27）**，模糊项另附随包分发的许可证正文作证。 |
| `docs/development/THIRD_PARTY_NOTICES_PLAN.md` | v3.1 → **v3.2 执行完成版**：§4 的 License 栏改为指向最终声明（**单一事实源，避免两处漂移**）；§5 三张"计划引入依赖"全部结清；§6 MinerU 许可证更正；§8 验收四项勾选。 |
| `docs/PROJECT_FILE_GUIDE.md` | 根目录清单与逐个说明补 `THIRD_PARTY_NOTICES.md`；**CARD-14 从"仅有设计文档"移入"已实现"**（原文写的是"src/ 中零引用"，已随之更新为 6 张卡零引用）。 |

### 二、必须记住的三处许可证更正（核实后，不是印象）

1. **MinerU 不是 AGPL-3.0。** 其现行许可为 **"MinerU Open Source License" = Apache-2.0 + 附加条款**：商用免费，但"你与关联方合并计算"下 MAU > 1 亿、或月收入 > 2000 万美元时须另取商业许可；**基于它向第三方提供在线服务须显著署名 MinerU**；违反任一条许可证自动终止。因此"AGPL 类依赖必须隔离为可选 extras"这条红线**当前没有适用对象**（隔离仍保留，但理由是体量与可选性，不是许可证传染）。
2. **`pytest-asyncio` 是 Apache-2.0**，不是 MIT。
3. **`openpyxl` / `Pillow` 未 pin 但必须登记**：分别由 `akshare`、`pdfplumber`+`reportlab`+`streamlit` 传递引入，同时**被本项目代码直接调用**（前者解析 `.xlsx`，后者渲染披露页 bbox 高亮），故按"明确影响运行的关键传递依赖"登记。

### 三、CARD 台账

| CARD | 变化 |
|---|---|
| 14 Prompt Registry | 代码/测试/文档全部落地，**成为台账里第一张走完 `[x]` 的卡**。`src/agents/prompts/`：11 段真实提示词出栈 + `registry.lock.json` 版本锁 + `RUN_PROMPT_BUNDLES`；`prompt_hash` **首次真正被赋值**并进入 Run Manifest（此前全仓无人赋值）。 |
| 07 Run Manifest | **跨卡修复一处不可见的交付缺口**：`.gitignore` 的裸写 `runs/` 把源码包 `src/cn/runs/`（四个 `.py`）一起忽略了整整一个开发周期。已锚定为 `/runs/`，并新增守卫 `tests/test_repo_hygiene.py`（详见该卡 §16）。 |

### 四、其他文档变更

- **`ARCHITECTURE.md`**：核心组件表新增"Prompt 注册表"一行；审计工件段的 `Prompt 哈希` 改为"由提示词注册表算出的 prompt 组合哈希"。
- **`COMPETITION_REQUIREMENTS_MATRIX.md`**：第三方清单行 `待建` → **现有**（指向 `THIRD_PARTY_NOTICES.md`）；Prompt 行 `待建` → **已建**；Skill 行 `待定` → **已决策：不建**（理由见 CARD-14 §16）。

---

## v3.2 编码前冻结版（2026-09-16）——创新体系正式 CARD 化

### 变更定位

把 v3.1 的四大创新体系**正式转化为可开发、可测试、可验收的 CARD，并融入现有架构**。本轮不是简单新增创新卡，而是先做创新能力与现有 CARD 的逐项重叠检查，**优先扩展已有 CARD，禁止重复建设**。

### 一、合并与扩展决策（为什么没新增重复卡）

| 创新能力 | 决策 | 理由与落点 |
|---|---|---|
| 会计恒等/表格结构/期间约束 | 升级 CARD-22 为 ACME | 独立数据结构（ConstraintViolation/IntegrityReport）+ 算法 + 测试体系 → 保留独立卡；调用 CARD-01/02 与现有 FinancialPeriodEngine，**不重复实现 period logic** |
| Cross-source reconciliation | 扩展 CARD-13 + CARD-22 F5 | 检测分类留在 ACME（MATCH/ROUNDING_MATCH/CONFLICT/NOT_COMPARABLE），**裁决职责扩展进 CARD-13**（三态区分） |
| Cross-modal consistency | 并入 CARD-22 F6 | 无独立模块，作为 ACME 约束族之一 |
| Financial Claim Passport / verify_claim | 升级 CARD-23 | 保留独立卡（对象序列化 + 五态验证器有独立算法）；与 CARD-09（Claim 模型）/Validator/Audit（CARD-07）集成，**不重复造 Claim 模型** |
| Claim 依赖语义 REQUIRED/SUPPORTING/OPTIONAL | 扩展 CARD-09 | 已建立 dependency_metadata 契约（MASTER_PLAN §9.1），本版把传播规则细化入 CARD-09 §7b + Thesis 数据模型 |
| Thesis model / minimal cut set | 升级 CARD-24 | 建立在 CARD-09 Claim Graph 之上，图算法独立 → 独立卡 |
| Version lineage / 三态 / 增量重算 | 升级 CARD-25 | 独立引擎 + 与 CARD-13 三态/裁决联动 |
| FinFuzz | 升级 CARD-26 + 集成 CARD-11 | **明确为测试框架**；集成进 Benchmark（per-error-type 指标 + ablation），不与业务主链重复 |
| Controlled Environment Guard | **并入 CARD-01（不单独做卡）** | 指令明确"可以并入 Document Intelligence 和 Agent Orchestration CARD，不必单独做大 CARD" |
| 双赛定位 | 新增 DUAL_COMPETITION_POSITIONING.md | 同一技术两套叙事，单独成文 |

### 二、CARD 变更清单

| CARD | 原名称（v3.1） | 新名称（v3.2） | 变化 |
|---|---|---|---|
| 22 | Accounting Integrity Validator（ACEE） | **ACME**（Multimodal Evidence Engine） | 六类约束族 + tolerance policy + 跨源四分类 + 跨模态，升级 22 字段 |
| 23 | Financial Proof Object / Verifier（PCIR） | **Financial Claim Passport & Proof Verifier** | 对外名"金融AI结论护照"；verify_claim() 五态（VERIFIED/DEGRADED/STALE/BLOCKED/CONFLICTED）；6 项 proof；升级 22 字段 |
| 24 | Thesis Fragility Map | **Thesis Fragility Engine** | Thesis 模型、minimal cut set、numeric fragility（阈值白名单）、Monitoring Plan；升级 22 字段 |
| 25 | Temporal Revalidation | **Temporal Revalidation Engine** | Version Lineage 四态、三态区分、affected-subgraph 增量重算、impact analysis；升级 22 字段 |
| 26 | FinFuzz | **FinFuzz（Adversarial Financial Benchmark）** | 10 类 operator + per-error-type 指标 + extractor/checker 区分 + CARD-11 集成；升级 22 字段 |
| 01 | Document Intelligence Layer |（保持）| 新增 §9b Controlled Environment Guard（内容隔离/注入防护/路径拦截/禁外网） |
| 09 | Claim-Evidence Graph |（保持）| Claim 加 dependency_metadata/temporal_status/verification_status；新增 Thesis 数据模型；§7b 依赖传播规则表 |
| 11 | Real-world Benchmark |（保持）| 新增对抗组指标（FinFuzz 集成）+ §7b 全创新 ablation 表 |
| 13 | Source Conflict Resolver |（保持）| 新增 §7b 三态区分（DATA_CONFLICT/VERSION_SUPERSESSION/NEW_INFORMATION）+ ACME 四分类裁决责任 |

### 三、其他文档变更

- **ARCHITECTURE_V2.md**：v3.2 版头 + 新叙事（"面向 A 股投研的多模态可验证与可证伪金融智能体"）；§1 主链加入 ACME Constraint Layer / Claim Passport / Fragility Engine / Temporal Revalidation / FinFuzz 外部测试环；§8 全面重写为四创新冻结命名
- **MASTER_PLAN.md**：v3.2 修订说明；卡片索引 22–26 更名；依赖图更新；排期窗口更新（ACME F1–F4 / F5–F6 分段）；§5.3 工作量核算（初赛 ≈89 人日，P0 68 人日铁定完成优先级）
- **COMPETITION_REQUIREMENTS_MATRIX.md**：创新行更新为 ACME / Passport / Fragility / Temporal / FinFuzz + ablation
- **DEMO_FLOW.md**：4b 改名 ACME；7b 升级为 Claim Passport + **VERIFY CLAIM**（五态）；F9 更新为增量重算 impact；创新总结表 5 行；答辩表新增"VERIFY CLAIM 不经过 LLM"问答
- **INNOVATION_DESIGN.md**：命名冻结（ACME/Passport）；ACME 六类约束族机制；verify_claim 五态；FinFuzz E2 示例修正（31,000 亿元量级错误）
- **DUAL_COMPETITION_POSITIONING.md（新增）**：双赛同构叙事

### 四、工作量与冻结点（Scope Check 结论）

- 初赛（P0+P1）≈ 89 人日；4 条并行 Track（A 20 / B 16 / C 19 / D 21.5）
- 不可裁剪：01/02/03/04/05/07/08/09/10/22/23（P0 68 人日铁定完成）
- 裁剪顺序：13 → 25 → 24 → 06 → 26
- Code Freeze 不变：2026-10-15

---

## v3.1 编码前冻结版（2026-09-16）

### 变更总览

| 维度 | v3.0 | v3.1 |
|---|---|---|
| 金融数据模型 | source_period/economic_period 未分离；report_type 语义缺失 | 完全分离；report_type×"本报告期"语义映射 |
| Claim 模型 | claim_type 与 temporal_status 混合；confidence 无校准 | claim_type（fact/inference/opinion）与 temporal_status（historical/current/forward_looking）分离；verification_status 取代 confidence |
| Evidence/Calculation 边界 | derived values 可误作 Evidence | 明确 derived values 不得作为 Evidence |
| Claim-Evidence Graph | 依赖语义不严格 | REQUIRED/SUPPORTING/OPTIONAL 三级依赖 + 传播规则 |
| 创新体系 | 无系统创新设计 | 四大创新：ACEE / FPO / Thesis Fragility / FinFuzz |
| 新增 CARD | 21 张（01-21） | 26 张（01-26，新增 22-26） |
| Demo 剧本 | 11 步 | 12 步（含 3 个创新展示步骤） |
| 新增顶层文档 | — | INNOVATION_DESIGN.md |

### 金融逻辑与数据模型修正（10 项）

| # | 修正项 | 落点 |
|---|---|---|
| A | report_type×"本报告期"语义映射（annual→FY, semiannual→H1, Q1→Q1 single, Q3→Q3 single） | ARCHITECTURE §3.2 |
| B | source_period 与 economic_period 分离 | ARCHITECTURE §3.2 |
| C | TTM PE 与 Forward/NTM PE 分离 | ARCHITECTURE §3.10 |
| D | 股本字段拆分（shares_outstanding_end / weighted_average_basic / diluted） | ARCHITECTURE §3.8 |
| E | revenue 字段不过度归一化 | ARCHITECTURE §3.9 |
| F | 比率经济意义保护 | ARCHITECTURE §3.11 |
| G | 新增 Financial Statement Integrity Validator | CARD-22 |
| H | 因果 Claim 三级区分（explicit_attribution / analyst_inference / unsupported_causal） | ARCHITECTURE §3.3 |
| I | 删除无校准 confidence，改用 verification_status | ARCHITECTURE §3.3 |
| J | claim_type 与 temporal_status 分离 | ARCHITECTURE §3.3 |

### Point-in-Time 与版本语义修正

| 修正项 | 说明 | 落点 |
|---|---|---|
| available_at / ingested_at 分离 | source_published_at = 文档实际发布时间；ingested_at = 系统摄入时间 | ARCHITECTURE §3.2 |
| conflict 与 supersession 分离 | Conflict = 同期矛盾；Supersession = 新版替代旧版；Restatement = 追溯重述 | ARCHITECTURE §3.16 |

### Evidence/Calculation/Claim 语义边界修正

- derived values 不得作为 Evidence（Evidence 必须来自原始文档或 snapshot）
- Calculation 输入必须引用 Evidence，输出可被其他 Calculation 引用
- Claim 可引用 Calculation 输出作为 derived_from

### Claim-Evidence Graph 改造（fail-closed）

- REQUIRED：缺失则 Claim blocked
- SUPPORTING：缺失则 Claim degraded
- OPTIONAL：缺失不影响 Claim status
- 传播规则：任一 REQUIRED 依赖 blocked → Claim blocked

### 新增 Claim Synthesis Stage

- 在 Claim Extraction 之后、Report Checking 之前
- 合并重复 Claim、解决矛盾 Claim、补充缺失依赖

### 补齐 Parser 与 Source Locator 抽象

- SourceLocator：PDF→page/bbox, Excel→sheet/cell, CSV→row/column, TXT/MD→line_start/line_end
- 所有 ExtractedFact 必须携带 SourceLocator

### Audit Trail / Replay 修正

- Replay 与 Re-execution 分离：Replay = 回放已记录事件；Re-execution = 重新执行
- events.jsonl 增强：新增 event_subtype、previous_hash、event_hash
- tamper-evident hash chain：SHA256(previous_hash + canonical_json(event))

### 补充 PeerSet Methodology

- 可比集选择标准：行业/规模/业务相似度
- 可比集排除规则：ST/*ST、上市不足一年、异常财务
- 可比集有效期：定期复核（季度/半年度）

### 修正与扩展 Benchmark

- 新增 FinFuzz mutation detection 指标
- 新增 FPO verification pass rate
- 新增 Thesis Fragility propagation accuracy
- 新增 Temporal Revalidation latency

### 新增 Controlled Environment Guard

- 禁止外网访问（除白名单 LLM API）
- 禁止写入系统目录
- 禁止执行未授权命令
- 所有文件访问记录 sha256

### 四大创新体系

| 创新 | 痛点 | 技术机制 | CARD |
|---|---|---|---|
| ACEE | 传统 OCR 无法发现"不可能成立"的解析结果 | 会计约束验证 + 异常定位 | CARD-22 |
| FPO | 传统研报结论无法独立验证 | 完整证明链 + 纯确定性验证 | CARD-23 |
| Thesis Fragility | 传统研报无法回答"投资逻辑最依赖什么" | REQUIRED 依赖分析 + 单点依赖检测 | CARD-24 |
| FinFuzz | 传统测试无法系统性检测金融语义错误 | 10 类 mutation suite | CARD-26 |

### 新增 CARD（5 张）

| CARD | 名称 | 优先级 | 阶段 |
|---|---|---|---|
| 22 | Accounting Integrity Validator | P0 | 初赛 |
| 23 | Financial Proof Object / Verifier | P0 | 初赛 |
| 24 | Thesis Fragility Map | P1 | 初赛增强 |
| 25 | Temporal Revalidation | P1 | 初赛增强 |
| 26 | FinFuzz | P1 | 初赛增强 |

### Demo 重设计

- 从 11 步扩展到 12 步
- 新增步骤 4b：ACEE 创新展示（会计约束自检）
- 新增步骤 7b：FPO 创新展示（证明对象验证）
- 新增步骤 10b：Thesis Fragility 创新展示（脆弱性分析）
- 修正 E2 示例：3.1 亿元写成 31,000 亿元（量级错误，非单位错误）
- 新增失败注入 F8（FinFuzz 量级错误）、F9（Temporal Revalidation）

### 工作量与并行开发

- 4 条并行工作流：Track A（数据层）/ Track B（计算层）/ Track C（创新层）/ Track D（展示层）
- Critical Path：01→07→02→22→04→03→06→05→08→09→23→24→25→10→...
- Code Freeze：10-15

---

## v3.0 Competition Edition（2026-09-16）

### 变更总览

| 维度 | v2.0 | v3.0 |
|---|---|---|
| 竞赛定位 | 覆盖全部七个赛题 | 赛题2主方向 + 赛题5第二核心 + 赛题6输出 + 赛题4工具 + 赛题7内评 |
| 主链 | Provider→工具→研报（偏数据管道） | 真实文档→Document Intelligence→Normalization→Evidence→确定性工具→诊断→Claim→核查→估值→图谱→备忘录→Validator→Evidence Pack→Audit Replay |
| 文档结构 | MASTER_PLAN + 16 卡 | MASTER_PLAN + 3 顶层文档（ARCHITECTURE_V2 / COMPETITION_REQUIREMENTS_MATRIX / DEMO_FLOW）+ 21 卡 + THIRD_PARTY_NOTICES_PLAN + CHANGELOG |
| 卡片字段 | 不统一 | 20 个统一字段（目标→竞赛阶段），agent 可独立执行 |
| 金融计算假设 | YTD 直接 QoQ、DCF=股价、区间交并集、A/B/C/D 总分、多空加权评分 | YTD 强制单季换算、EV 桥、分方法展示+dispersion、零权重诊断、零评分对照 |
| 工程取向 | 多 Agent / MCP / Skill / 全量拆分前端为卖点 | 去名词化：Multi-Agent 降 P2（强制消融）、MCP 降 P3（入场合条件）、Skill 去空壳、前端最小增量 |

### 逐项修改与理由

#### 竞赛定位收敛

**修改**：放弃"覆盖七赛题"叙事。赛题1（数据结构化提取）升级为系统级 **Document Intelligence Layer**；赛题3（产业链）降 P3 决赛可选。
**理由**：竞赛评分考察"任务完成度、数据准确性、可追溯"，而不是功能广度。堆功能挤占 P0 开发窗口，且每个浅功能都会在答辩中被追问穿。

#### 主链重定义

**修改**：主链起点从"provider 数据"改为"真实金融文档"，终点从"生成研报"延伸到"Evidence Pack + Audit Replay"。
**理由**：评委可现场验证的入口是上传真实 PDF，出口是可离线复核的证据包——首尾都是"可核验"的物理载体。

#### 金融逻辑硬伤修正（v2 五处错误）

| v2 错误 | v3 修正 | 落点 |
|---|---|---|
| 对 YTD 累计值直接 `compute_qoq` | 强制前置 `convert_ytd_to_single_quarter()`（100/230/390/540→100/130/160/150）；flow/stock 区分差分语义 | CARD-02/03 |
| 同比统一 `(cur-prev)/abs(prev)` | 盈利状态迁移五分支：正常/扭亏为盈/由盈转亏/亏损扩大收窄/零基期禁百分比 | CARD-03 |
| DCF 估值结果直接当股价 | EV 桥：EV−净债务−少数股东权益+非经营资产=Equity Value，再除稀释股本 | CARD-16（降 P2 决赛） |
| DCF 与相对估值区间取交/并集 | 分别展示 DCF/PE/PB/PS 区间 + 报告 method dispersion | CARD-08/16 |
| 多空评分 `Σ(argument×(1+0.5×evidence_count))` 与 A/B/C/D 加权总分 | 全部删除；多空只输出结构化对照（六产物），质量评估改零权重多维诊断 | CARD-19/17 |

**理由**：金融专业性是评分项，也是答辩必被追问项。无依据的公式比没有公式更糟。

#### 新增模块（v3 七个新卡）

| 新卡 | 模块 | 理由 |
|---|---|---|
| CARD-01 | Document Intelligence Layer | "从报告数字跳回 PDF 页"是竞赛最重要展示能力 |
| CARD-02 | Financial Normalization | 单位与口径错误是真实研报高频错误 |
| CARD-04 | Accounting Scope / Restatement Detection | 更正公告/重述下直接同比是错误 |
| CARD-07 | Run Manifest + events.jsonl | 可复现的物理基础 |
| CARD-09 | Claim-Evidence Graph | 系统核心创新：结论→计算→证据→PDF 页逐层可溯 |
| CARD-12 | Evidence Pack + Audit Replay | 提交成果物 + 历史任务重放 UI |
| CARD-13 | Source Conflict Resolver | 真实材料必然多版本冲突 |

#### 优先级重排

| 模块 | v2 | v3 | 理由 |
|---|---|---|---|
| Multi-Agent 编排 | P0 主架构 | P2（CARD-18） | 无指标收益不为技术名词买单 |
| MCP Server | P0/P1 | P3（CARD-20） | 初赛不考 MCP |
| Skill 体系 | 独立卡片 | 并入 CARD-14 | 不建空壳目录 |
| DCF | P0 | P2 决赛 | 相对估值已支撑初赛 |
| Benchmark | 末尾补 | P0 贯穿（CARD-11） | 指标与阈值随模块同步建立 |
| 产业链 | P1 | P3（CARD-21） | 线性加总公式无金融意义 |

#### 新增顶层文档

- `COMPETITION_REQUIREMENTS_MATRIX.md`：竞赛要求→模块→状态→卡片→验收→Demo 体现
- `ARCHITECTURE_V2.md`：竞赛版端到端架构、核心数据模型
- `DEMO_FLOW.md`：5 分钟 Demo 主故事 + 错误注入清单 + 失败注入场景
- `THIRD_PARTY_NOTICES_PLAN.md`：依赖合规计划

---

## v2.0 → v3.0 旧卡映射表

| v2 旧卡 | v3 去向 | 处置说明 |
|---|---|---|
| 01_workbench_split | CARD-15 | 全量拆分 → 最小增量 11 页 |
| 02_unified_task_system | CARD-07（部分） | 任务记录由 Run Manifest 承接 |
| 03_snapshot_catalog | 不单列卡 | snapshot 能力保留 |
| 04_fundamentals | CARD-03 | 指标体系重写 |
| 05_dcf_valuation | CARD-16（P2 决赛） | EV 桥修正后降级 |
| 06_report_checker | CARD-05 | 结构化 JSON → 自然语言草稿升级 |
| 07_report_scorer | CARD-17 | 加权总分删除，改零权重诊断 |
| 08_multiagent_orchestrator | CARD-18（P2） | 强制消融四问 |
| 09_bull_bear_debate | CARD-19（P3） | score 公式删除 |
| 10_buy_side_memo | CARD-10 | 解除 Multi-Agent 强依赖 |
| 11_document_parser | CARD-01 | 窄范围 → 8 类输入 |
| 12_industry_chain | CARD-21（P3） | 四量数学重设 |
| 13_benchmark_ablation | CARD-11（P0 贯穿） | 提前到第一模块 |
| 14_skill_prompt_assets | CARD-14 | PromptSpec 五字段 |
| 15_mcp_server | CARD-20（P3） | 入场合条件 |
| 16_retrieval | CARD-06 | chunk/evidence 分离 |
| （无旧卡） | CARD-02/04/07/08/09/12/13 | 新增 |

---

## 未变更事项（明确保留）

Evidence Ledger、Validator、Point-in-Time/available_at、Snapshot Provider、确定性 Python 金融计算、fail-closed 原则、复现信息记录、Agent Tool Contract、离线测试体系、FastAPI + Streamlit 技术栈，全部原样保留并继续作为系统底座。
