# 库存核对 · 参考手册

## 1. CRM 接口

复用 `tplink-crm-readonly/scripts/crm_query.py` 的 `make_opener()` / `resolve_creds()` / `login()` / `crm_api()`。
`crm_api()` 返回 `$CRM_BASE/api`（域名来自配置项 `crm_base`，仓库里不写死），拼路径时**不要再写 `/api`**。

### `/inv/findInvQtyTab?productModel=<型号>`（GET）
返回 `{"list":[...]}`。每个型号返回 32 个仓各一行（含 qty=0 的仓）。行字段：

| 字段 | 含义 |
|---|---|
| `model` | 型号（精确匹配要用它再筛一遍，接口本身是前缀模糊） |
| `invName` | 仓号，如 TP144、HLJ44 |
| `invAlias` | **仓库别名，判定可发的唯一依据**，如 深圳中心仓 / 总部暂停出货仓 |
| `qty` | 账面库存（非可用承诺） |
| `orderIntransitNum` | 在途（多为 null） |
| `orderQty` | 订单占用（多为 null，不可信） |
| `lifeCycle` | 生命周期，如 量产 |
| `productLabelName` | 如 项目机型 |

### `/inv/findInvPage?start=0&limit=500`（GET）
返回 `{"results":[...],"totalCounts":N}`，只含当前登录账号所属办事处的仓。
字段含 `invName / invAlias / officeName / address / remark / borrowInv / shippingOrg`。
用于判「本办仓」，取不到不要猜。

## 2. 仓库别名全表（实测 2026-12-04，凡型号都返回这 32 个仓号）

| 仓号 | 别名 | 判定 |
|---|---|---|
| CD06 / HCD06 | 成都中心仓 | 可发 |
| CS01 / HCS01 | 长沙成品仓 | 可发 |
| FZ01 / HFZ01 | 福州成品仓 | 可发 |
| HZ01 / HHZ01 | 杭州成品仓 | 可发 |
| JN06 / HJN06 | 济南中心仓 | 可发 |
| NJ06 / HNJ06 | 南京中心仓 | 可发 |
| SZ04 / HSZ04 | 深圳成品仓 | 可发 |
| WH01 / HWH01 | 武汉成品仓 | 可发 |
| HLJ02 / TP102 | 深圳总部成品仓 | 可发 |
| HLJ41 / TP141 | 深圳全国共享仓 | 可发 |
| HLJ44 / TP144 | 深圳中心仓 | 可发 |
| HLJ54 / TP154 | 深圳总部成品仓（TP154) | 可发 |
| NC01 / HNC01 | 南昌成品仓 | 可发（本办） |
| HLJ52 / TP152 | **总部暂停出货仓** | **不可发** |
| NC11 / HNC11 | **南昌借样仓（无实物）** | **不可发** |
| NC02 / HNC02 | 南昌成品待处理仓 | 待确认，按不可发保守处理 |

注意：
- H 前缀仓与对应非 H 仓别名相同（同一实体仓的两套仓号），不要当成两个仓重复报数，也不要按 H 前缀判退货——`HLJ44` 就是可发的深圳中心仓。
- 「成品待处理仓」remark 写「存放借样归还、退货、暂停出货等产品」，默认不计可发；若用户明确说它算现货，再单独放开。

## 3. 清单读取的列位陷阱

清单模板各异，列位几乎每次不同。**先探前 8~20 行表头再读**，按「序号 / 设备名称 / 型号·规格型号 / 数量 / 单位 / 小计」提示词定位列号。

实测 `TP-LINK全光网络产品合同.xlsx`：
- 只有「合同」sheet 有数据；第 7 行小节标题「一、产品」，第 8 行列标题，产品明细第 9~21 行，第 22 行合计（220675 元）。
- **A=名称、B=形号（型号，原文是「形号」笔误）、C=规格参数、D=单位、E=数量、F=单价、G=金额**。
- 第 13/19/20 行的型号单元格含 2 个 TL- 型号（换行分隔），数量是整套价不是每件：
  - `TL-NOLT800-X3` + `TL-NOLT800-LPU16-26T*2`（业务板 2 块）
  - `TL-NFW6430` + `TL-FW-LIS-ALL-E`
  - `TL-NASG5007` + `TL-FW-LIS-ALL-E`

归并示例：
- `TL-SM610-OLT64` 出现在行14（OLT光模块 19）和行16（分光模块 2）→ 需求 21。
- `TL-FW-LIS-ALL-E` 随行19、行20 两套设备各 1 个 → 需求 2。

## 4. 无 openpyxl 环境的兜底

本机 Python 3.13 没装 openpyxl，`python -m pip install openpyxl` 报「无 pypi 源」，所以 `inv_alias.py --from` 不可用。兜底路径：

1. 用表格工具（sheet-agent）读清单，拿到「型号 + 需求数量」明细。
2. 写一个小驱动脚本，`sys.path` 指向本 skill 的 `scripts/` 和 `tplink-crm-readonly/scripts/`：
   ```python
   import crm_query as Q, inv_alias as A
   op = Q.make_opener(); e, p = Q.resolve_creds([]); Q.login(op, e, p)
   local = A.office_invs(op)
   items = [(m, n) for m, n in [("TL-NGP650-S2-4G", 197), ...]]
   checked = [A.check(op, m, n, local) for m, n in items]
   payload = {"login": ..., "rule": ..., "local": sorted(local), "items": checked}
   from html_report import render
   render(payload, r"D:\...\库存核对.html")
   ```
3. 这样复用了 skill 的判定逻辑，不会出现两套口径打架。

## 5. 核对清单（交付前逐条过）

- [ ] 型号是精确匹配（不是前缀带出的近似型号）？近似型号是否列出供人工核对？
- [ ] 同型号需求已合并、多型号单元格已拆开、`*N` 后缀已当数量处理？
- [ ] 可发判定依据是 `invAlias` 而不是仓号前缀？
- [ ] 「待确认」仓（成品待处理仓）有没有非零库存？有的话单独提示用户。
- [ ] 授权类 SKU 全仓 0 是否提示「可能走订单开通」而非直接报断货？
- [ ] 本办仓是登录账号动态取的，没有写死仓号？
- [ ] 对客户只说账面可发量，没有承诺「下单一定发得出」？
- [ ] HTML 报告里每个产品的仓库明细含别名字段、能按「只看有货」过滤？
