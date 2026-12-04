---
name: tplink-inventory-check
description: 查 TP-LINK 全国分仓库存是否够合同/清单数量，按仓库别名判定有没有现货。当用户说「查库存」「这些型号够不够」「整张清单看下缺哪些」「哪个仓不能出货」「出个库存核对 HTML」时使用。核心口径：成品仓/中心仓/共享仓=有现货，借样仓（无实物）/暂停出货仓=不能出货，禁止按仓号前缀猜（HLJ44 是深圳中心仓，可发）。支持单型号、清单批量；**每次查库存都用脚本 `--html` 出单文件 HTML 报告**（总览 + 每产品仓明细），不要手写 HTML。
agent_created: true
---

# TP-LINK 库存核对（仓库别名口径）

## 概述

从销售 CRM 拉全国分仓账面库存，结合合同/清单的需求数量，判断每个型号够不够、哪些仓能发、哪些不能发，并可输出总览 + 每产品仓库详情 tab 的单文件 HTML 报告。

## ⚠️ 现货判定口径（最高优先级，用户 2026-12-04 明确）

**必须看仓库别名 `invAlias`，不许按仓号前缀猜。**

| 别名含 | 判定 | 举例 |
|---|---|---|
| 成品仓 / 中心仓 / 共享仓 | **可发（有现货）** | CD06 成都中心仓、TP144 深圳中心仓、HNC01 南昌成品仓、HLJ41 深圳全国共享仓 |
| 借样 / 无实物 / 暂停出货 | **不可发** | NC11/HNC11 南昌借样仓（无实物）、TP152/HLJ52 总部暂停出货仓 |
| 其他（如「成品待处理仓」） | 按不可发保守处理，标「待确认」 | NC02/HNC02 南昌成品待处理仓（存放借样归还、退货、暂停出货品） |

血泪教训：
- 曾按「HLJ 前缀=返修仓」一刀切，把 HLJ44（深圳中心仓）当不可发，导致 `TL-TUMS1500-N-SA` 误判为「仅返修不可发」。
- 曾按「只有 HLJ52/TP152 不能出」的仓号清单倒推——数字碰巧对，但理由是猜的，换个仓就翻车。**别名是唯一依据**（`findInvQtyTab` 返回行里直接带 `invAlias` 字段）。
- 别名相同但仓号不同是常态（如 CD06/HCD06 都叫成都中心仓，TP144/HLJ44 都叫深圳中心仓），按别名判定即可，不要去重。

其他必须遵守的口径：
- `qty` 是**账面库存**，接口没有可信的订单占用字段（`orderQty` 多为 null），不可用「账面够」承诺「现在下单一定发得出」。
- 本办仓按登录账号动态取（`findInvPage`），**不写死任何办事处的仓号**；取不到时本办列显示 0/ `-`，不猜。
- 授权类 SKU（如 `TL-FW-LIS-ALL-E` 特征库）全仓 0 属正常，可能走订单开通不备实物库存，结论里提示人工确认，不要直接当「断货」。
- 接口 `productModel` 是**前缀模糊匹配**，必须按型号精确相等再筛；同时列出近似型号供核对（如 `TL-NGP650-S2-4G` 会带出 `TL-NGP650-S2-4GP`）。
- 同一个型号在清单里出现多次，需求数量要**按型号合并**；单元格含多个 TL- 型号（换行/斜杠/加号分隔）要逐件拆开，`*2` 这类后缀是数量标记不是型号的一部分。

## 快速开始

```bash
PY=python
S=<skill目录>/scripts

# 按型号查（需求数量默认 0，只查量）
$PY $S/inv_alias.py TL-KSG400 TL-AS8230

# 按清单批量查（自动探型号/数量列，标缺口）
$PY $S/inv_alias.py --from 清单.xlsx

# 列位探不准时显式指定（A=1）
$PY $S/inv_alias.py --from 清单.xlsx --model-col 2 --qty-col 5

# 出单文件 HTML 报告（总览 tab + 每产品仓库详情 tab）
$PY $S/inv_alias.py --from 清单.xlsx --html 库存核对.html

# JSON 给程序读 / 离线自测
$PY $S/inv_alias.py --from 清单.xlsx --json -
$PY $S/inv_alias.py --selftest
```

- 退出码：`0` 全满足，`1` 有缺口，`2` 参数/配置问题。
- **凭据复用 `tplink-crm-readonly/scripts/crm_query.py` 的 `resolve_creds()`**，本技能不硬编码任何账号。
  提供方式按优先级（`crm_query.resolve_creds()`）：`--email/--password` 参数 →
  环境变量 `TP_CRM_EMAIL` / `TP_CRM_PASSWORD` → **配置文件 `crm` 段**
  （`~/.workbuddy/tplink-toolkit.config.json`，`install.py` 会问你填）→ `~/.workbuddy/MEMORY.md`。
- **依赖定位顺序**：`TP_CRM_SCRIPTS` 环境变量 → `~/.workbuddy/skills/tplink-crm-readonly/scripts`
  → 仓库内同级目录 `../../tplink-crm-readonly/scripts`。两个技能请装在同一 `skills` 目录下。
- **本机 Python 可能没装 openpyxl 且无 pypi 源装不上** → `--from` 不可用。兜底：用表格工具读清单拿到「型号+需求数量」，写成 `[(model, need), ...]`，直接调用 `inv_alias.check(op, model, need, local_set)`；或把清单临时转 xlsx 之外的格式手传型号。详见 `references/workflow.md`。

## 出 HTML 报告（**每次查库存都要出，且必须由脚本渲染**）

### 🚨 红线：不要手写 HTML

用户 2026-12-04 明确：**以后每次查库存都出这种表格 HTML**，格式就按 `html_report.py` 这套。
所以固定动作是加 `--html`，**不是**自己拼 HTML 字符串 —— 报告里几万个字符全部由脚本生成，
不占模型 token，也保证每次长得一样。

```bash
python inv_alias.py --from 清单.xlsx --html 库存核对.html --title "某项目 · 库存核对"
```

- `--html <路径>`：出单文件离线报告（无外链、无 CDN、双击即开）。
- `--title <标题>`：报告标题，不传默认「TP-LINK 产品库存核对」。**写项目名时用泛称**，别写客户全名。
- 同一个文件重复生成会直接覆盖。

产物结构：
- 顶部统计卡（型号数 / 不满足数 / 需求 / 可发 / 不可发仓）
- 总览 tab：总表 + 可发率进度条，点行跳详情
- 每个产品一个详情 tab：需求/可发/不可发/本办/结论 + 该型号全部仓明细（仓号、别名、数量、判定、占需求比），可切「只看有货」
- 仓数量、判定、结论全部来自接口返回，**脚本里没有任何一处写死仓号或库存数字**

> 唯一例外：需要额外加「说明段/备注」这类接口给不出的内容时，可以手写一小段 HTML 包在外层，
> 但**主表必须由脚本生成**，不要重画。

## 工作流

1. **读清单**：本地 xlsx 交给表格工具读，先探表头列位（型号列常写成「形号」笔误，数量列常是 E 列）；不要凭默认列位硬读。
2. **归并需求**：同型号合并；拆多型号单元格；识别 `*2` 数量后缀；排除合计/小计/合同条款行。
3. **查库存**：用 `inv_alias.py`（或 check() 函数），按别名判定可发，精确匹配型号。
4. **复核**：把「不满足」和「不可发仓有货」的型号逐个看别名，确认判定理由；授权类 SKU 单独提示。
5. **交付**：**必须给 HTML 报告**（`--html`）+ 一句话文字结论；对客户只说「账面可发量」，承诺发货前先确认调拨。

详细字段、接口、踩坑记录见 `references/workflow.md`。

## 资源

- `scripts/inv_alias.py` —— 查询/判定/输出主脚本（含 `--selftest`）。
- `scripts/html_report.py` —— HTML 渲染模块，暴露 `render(payload, out_path, title=None)`。
- `references/workflow.md` —— 接口字段、仓库别名全表、清单列位陷阱、无 openpyxl 兜底、核对清单。
