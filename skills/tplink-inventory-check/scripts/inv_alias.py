#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""TP-LINK 全国库存核对（按仓库别名判定是否可发）。

用法：
    python inv_alias.py TL-KSG400 TL-AS8230          # 按型号查，默认需=0（查量）
    python inv_alias.py --from 清单.xlsx              # 按清单批量查（自动探型号/数量列）
    python inv_alias.py --from 清单.xlsx --html 报告.html   # 出单文件 HTML 报告
    python inv_alias.py --from 清单.xlsx --json -      # 结果转 JSON
    python inv_alias.py --selftest                     # 离线自测

判定口径（用户 2026-12-04 明确，不要按仓号前缀猜）：
    可发   = invAlias 含「成品仓 / 中心仓 / 共享仓」
    不可发 = invAlias 含「借样 / 无实物 / 暂停出货」
    其他   = 按不可发保守处理，标「待确认」（如「成品待处理仓」）
    qty 是账面量，不含订单占用/在途；本办仓按登录账号动态取。
"""
import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))


def _crm_scripts_dir():
    """定位 tplink-crm-readonly/scripts：环境变量 > 用户技能目录 > 仓库内同级目录。"""
    env = (os.environ.get("TP_CRM_SCRIPTS") or "").strip()
    if env and os.path.isdir(env):
        return env
    cands = [
        os.path.join(os.path.expanduser("~"), ".workbuddy", "skills",
                     "tplink-crm-readonly", "scripts"),
        # 仓库内直接跑：<repo>/skills/tplink-inventory-check/scripts -> ../../tplink-crm-readonly/scripts
        os.path.abspath(os.path.join(HERE, "..", "..", "tplink-crm-readonly", "scripts")),
    ]
    for c in cands:
        if os.path.isdir(c):
            return c
    return cands[0]


CRM_SCRIPTS = _crm_scripts_dir()
sys.path.insert(0, CRM_SCRIPTS)
try:
    import crm_query as Q  # noqa: E402
except ImportError:
    sys.exit("找不到 tplink-crm-readonly/scripts/crm_query.py（已试 %s）。\n"
             "请把两个技能装在同一 skills 目录下，或用环境变量 TP_CRM_SCRIPTS 指向它。"
             % CRM_SCRIPTS)

CAN = ("成品仓", "中心仓", "共享仓")
NO = ("借样", "无实物", "暂停出货")
UA = {"User-Agent": "Mozilla/5.0"}


def judge(alias):
    a = alias or ""
    if any(k in a for k in NO):
        return "no", "不可发"
    if any(k in a for k in CAN):
        return "yes", "可发"
    return "gray", "待确认"


def _get(op, path, params, timeout=60):
    url = Q.crm_api() + path + "?" + urllib.parse.urlencode(params)
    return json.loads(op.open(urllib.request.Request(url, headers=UA),
                              timeout=timeout).read().decode("utf-8"))


def inv_rows(op, model):
    j = _get(op, "/inv/findInvQtyTab", {"productModel": model})
    return j.get("list") or []


def office_invs(op):
    try:
        j = _get(op, "/inv/findInvPage", {"start": 0, "limit": 500})
        return {r.get("invName") for r in (j.get("results") or []) if r.get("invName")}
    except Exception:
        return set()


def check(op, model, need, local_set):
    rows = inv_rows(op, model)
    want = str(model or "").strip().upper()
    exact = [r for r in rows if str(r.get("model") or "").strip().upper() == want]
    near = sorted({r.get("model") for r in rows
                   if str(r.get("model") or "").strip().upper() != want})
    whs, avail = [], 0
    for r in sorted(exact, key=lambda x: -(x.get("qty") or 0)):
        inv, q = r.get("invName"), (r.get("qty") or 0)
        alias = r.get("invAlias") or ""
        state, label = judge(alias)
        if state == "yes":
            avail += q
        whs.append({"inv": inv, "alias": alias, "qty": q, "state": state,
                    "label": label, "local": inv in local_set,
                    "lifeCycle": r.get("lifeCycle")})
    blocked = sum(w["qty"] for w in whs if w["state"] in ("no", "gray"))
    gray = sum(w["qty"] for w in whs if w["state"] == "gray")
    local = sum(w["qty"] for w in whs if w["state"] == "yes" and w["local"])
    intransit = sum(r.get("orderIntransitNum") or 0 for r in exact
                    if judge(r.get("invAlias"))[0] == "yes")
    if not need:
        vd = "查量"
    elif avail >= need:
        vd = "本办够" if local >= need else "够(需调拨)"
    elif avail == 0 and blocked > 0:
        vd = "仅不可发仓有货"
    else:
        vd = "缺 %d" % (need - avail)
    return {"model": model, "need": need, "available": avail, "blocked": blocked,
            "gray": gray, "local": local, "intransit": intransit, "verdict": vd,
            "note": ("无精确型号，近似：%s" % ", ".join(near[:4])) if (not exact and near) else "",
            "warehouses": whs}


def detect_columns(ws, scan=20):
    keys_m = ("型号", "规格型号", "设备型号", "产品型号")
    keys_q = ("数量", "数目", "采购数量")
    for r in range(1, min(scan, ws.max_row) + 1):
        mi = qi = None
        for c in range(1, ws.max_column + 1):
            v = ws.cell(row=r, column=c).value
            if not isinstance(v, str):
                continue
            s = re.sub(r"[（(][^）)]*[）)]", "", v).strip()
            if not s:
                continue
            if mi is None and any(s == k or s.endswith(k) for k in keys_m):
                mi = c
            elif qi is None and any(s == k or s.endswith(k) for k in keys_q):
                qi = c
        if mi and qi:
            return mi, qi, r
    return None


def load_xlsx(path, sheet=None, model_col=None, qty_col=None):
    try:
        import openpyxl
    except ImportError:
        sys.exit("缺 openpyxl：pip install openpyxl；"
                 "或改用 --models 直接传型号/数量（本机无 pypi 源时装不上）")
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb[sheet] if sheet else wb.worksheets[0]
    det = detect_columns(ws)
    if det:
        mi, qi, hdr = det
        if model_col:
            mi = model_col
        if qty_col:
            qi = qty_col
        print("[列位] 表头第 %d 行：型号=%s 数量=%s" %
              (hdr, openpyxl.utils.get_column_letter(mi),
               openpyxl.utils.get_column_letter(qi)), file=sys.stderr)
        start = hdr + 1
    else:
        if not (model_col and qty_col):
            sys.exit("没识别出型号/数量表头，请用 --model-col/--qty-col 指定列号")
        mi, qi, start = model_col, qty_col, 1
    out = []
    for r in range(start, ws.max_row + 1):
        m = ws.cell(row=r, column=mi).value
        if not isinstance(m, str) or not m.strip():
            continue
        if str(m).strip() in ("型号", "合计", "小计"):
            continue
        q = ws.cell(row=r, column=qi).value
        try:
            q = int(float(q))
        except (TypeError, ValueError):
            q = 0
        out.append((m.strip(), q))
    return out


def print_report(items):
    head = "%-24s %4s %8s %6s %10s %6s  %s" % (
        "型号", "需", "可发", "本办", "不可发仓", "在途", "结论")
    print(head)
    print("-" * 82)
    bad = 0
    for x in items:
        print("%-24s %4d %8d %6d %10d %6d  %s" % (
            x["model"][:24], x["need"], x["available"], x["local"],
            x["blocked"], x["intransit"], x["verdict"]))
        if x["note"]:
            print("    !! " + x["note"])
        if x["gray"]:
            print("    待确认仓有货 %d（按不可发处理，需人工核实）" % x["gray"])
        if x["need"] and x["available"] < x["need"]:
            bad += 1
    print()
    print("合计 %d 个型号，%d 个不满足" % (len(items), bad))
    return bad


def main(argv):
    ap = argparse.ArgumentParser(description="TP-LINK 库存核对（按仓库别名判定可发）")
    ap.add_argument("models", nargs="*")
    ap.add_argument("--from", dest="xlsx")
    ap.add_argument("--sheet")
    ap.add_argument("--model-col", type=int)
    ap.add_argument("--qty-col", type=int)
    ap.add_argument("--json", dest="json_out")
    ap.add_argument("--html", dest="html_out")
    ap.add_argument("--title", help="HTML 报告标题（默认「TP-LINK 产品库存核对」；可写项目名）")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)

    if a.selftest:
        ok = sum([judge("深圳中心仓")[0] == "yes",
                  judge("深圳全国共享仓")[0] == "yes",
                  judge("长沙成品仓")[0] == "yes",
                  judge("南昌借样仓（无实物）")[0] == "no",
                  judge("总部暂停出货仓")[0] == "no",
                  judge("南昌成品待处理仓")[0] == "gray"])
        print("自测：%d/6 通过" % ok)
        return 0 if ok == 6 else 1

    items = [(m, 0) for m in a.models]
    if a.xlsx:
        items += load_xlsx(a.xlsx, a.sheet, a.model_col, a.qty_col)
    if not items:
        ap.print_help()
        return 2

    op = Q.make_opener()
    email, pwd = Q.resolve_creds(argv)
    who, office = Q.login(op, email, pwd)
    local_set = office_invs(op)
    print("[登录] %s / %s" % (who, office))
    print("[口径] 可发=%s；不可发=%s；其他待确认" % ("/".join(CAN), "/".join(NO)))

    checked = [check(op, m, n, local_set) for m, n in items]
    print()
    bad = print_report(checked)

    payload = {"generated": "本机查询", "login": "%s / %s" % (who, office),
               "title": a.title or "TP-LINK 产品库存核对",
               "rule": "可发=成品仓/中心仓/共享仓；不可发=借样仓(无实物)/暂停出货仓；其他按不可发保守处理",
               "local": sorted(local_set), "items": checked}
    if a.json_out:
        if a.json_out == "-":
            print(json.dumps(payload, ensure_ascii=False, indent=1))
        else:
            with open(a.json_out, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=1)
            print("已写 JSON:", a.json_out)
    if a.html_out:
        from html_report import render
        render(payload, a.html_out, a.title)
        print("已写 HTML:", a.html_out)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
