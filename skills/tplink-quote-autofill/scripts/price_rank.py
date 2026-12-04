# -*- coding: utf-8 -*-
"""品类比价：按价格升序输出同品类候选全量表（选型第一步专用）。

为什么需要它
------------
选型翻车从来不是"查不到型号"，是**看不到价格序列**。逐个 `--like` 查只能看到
单个型号的价，于是总会挑到"手边那个"，而不是"最便宜那个"。
本脚本先按品类把候选按价排出来，再让硬指标去筛。

价格口径（重要，别用错）
------------------------
选型库 `tplink_dealer_backup.json` 里每个产品都有 `crm` 字段，含
`catalog_price` / `wholesale_price` / `is_project_model` / `lifecycle`。

- **绝对值不可信**：`_meta.note` 明确写「平台价格不真实」。实测库里价普遍比
  CRM 实时价**高 45% 左右**，且比例不稳定（实测 0.44~0.79），**不能乘系数折算**。
- **排序也只能当粗筛**：早期实测同品类顺序与 CRM 一致
  （E201 238<163 / E501 394<218 / E521 459<243），但后来出现过反转，
  排序**不能当结论**。要定谁最便宜，必须加 `--crm` 查实时价重排。

→ 所以本脚本**只用来粗筛和圈定候选**，具体报价值必须再用 CRM 实查。
   本脚本**不做任何折扣计算**，也不输出"折算价"。

用法
----
    python price_rank.py 网桥
    python price_rank.py 吸顶 --cat2 AP
    python price_rank.py 电梯网桥 --specs
    python price_rank.py 1500 --cat1 无线 --limit 10
    python price_rank.py 网桥 --json          # 给程序读

    # 只看某个品类的现状（不给关键词也行）
    python price_rank.py --cat2 电梯网桥

输出
----
stdout 一张 markdown 表，按库价升序：

    序 | 库价 | 型号 | 品牌 | 项目机 | 名称 | 关键规格

`--specs` 追加一行关键规格摘录（频段/速率/端口/PoE/安装形态），用来过硬指标筛。
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import tpkit_config as CFG
except Exception:                                              # pragma: no cover
    CFG = None


# ---------------------------------------------------------------- 数据

def load_db(path=None):
    if not path:
        if CFG is None:
            raise SystemExit('找不到 tpkit_config.py，请用 --db 直接指定选型库路径')
        path = CFG.data_path('dealer_backup_json')
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def catalog_price(v):
    """取库内标价：优先 crm.catalog_price，退回 price_untrusted。"""
    crm = v.get('crm') or {}
    for k in ('catalog_price', 'wholesale_price'):
        p = crm.get(k)
        if isinstance(p, (int, float)) and p > 0:
            return float(p), k
    p = v.get('price_untrusted')
    if isinstance(p, (int, float)) and p > 0:
        return float(p), 'price_untrusted'
    return None, None


def is_project_model(v):
    crm = v.get('crm') or {}
    if crm.get('is_project_model'):
        return True
    return str(v.get('dealerProductType') or '') == '项目机型'


def lifecycle(v):
    crm = v.get('crm') or {}
    return crm.get('lifecycle_cn') or v.get('crm_lifecycle') or ('停产' if v.get('halt') else '在产')


# 硬指标关键词：频段 / 速率 / 端口 / 供电 / 安装形态
SPEC_KEYS = ('频段', '无线速率', '传输速率', '端口', 'PoE', '供电', '安装',
             '天线', '线径', '盘位', '路数', '带机', '功耗')


def spec_brief(v, limit=6):
    """抽关键规格几行，用来过硬指标筛。"""
    out = []
    for g in (v.get('spec') or []):
        for val in (g.get('values') or []):
            s = str(val).strip()
            if len(s) > 90:
                s = s[:88] + '…'
            if any(k in s for k in SPEC_KEYS):
                out.append(s)
            if len(out) >= limit:
                return out
    if not out:
        d = (v.get('desc') or '').replace('\n', ' ')
        if d:
            out.append(d[:150] + ('…' if len(d) > 150 else ''))
    return out


# ---------------------------------------------------------------- 筛选

def match(v, words, cat1, cat2, forms, excludes):
    if cat1 and cat1 not in str(v.get('cat1') or ''):
        return False
    if cat2 and cat2 not in str(v.get('cat2') or ''):
        return False
    name = str(v.get('name') or '')
    if forms and not all(f in name for f in forms):
        return False
    if excludes and any(e in name for e in excludes):
        return False
    if not words:
        return True
    hay = ' '.join([str(v.get('model') or ''), name,
                    str(v.get('cat1') or ''), str(v.get('cat2') or '')])
    return all(w.lower() in hay.lower() for w in words)


def collect(db, words, cat1, cat2, forms, excludes, include_halt):
    prod = db.get('products', db)
    rows = []
    for v in prod.values():
        if not include_halt and (v.get('halt') or lifecycle(v) == '停产'):
            continue
        if not match(v, words, cat1, cat2, forms, excludes):
            continue
        price, src = catalog_price(v)
        rows.append({'v': v, 'price': price, 'src': src})
    # 有价的按价升序，无价的排最后
    rows.sort(key=lambda x: (x['price'] is None, x['price'] if x['price'] is not None else 0))
    return rows


# ---------------------------------------------------------------- CRM 实时价

CRM_SCRIPTS = os.path.expanduser('~/.workbuddy/skills/tplink-crm-readonly/scripts')


def crm_lookup(models):
    """批量查 CRM 实时价（valid=True 的最低标准价）。任何失败都返回空 dict，不阻断排序。"""
    if not models:
        return {}
    try:
        if CRM_SCRIPTS not in sys.path:
            sys.path.insert(0, CRM_SCRIPTS)
        import crm_query as C                              # noqa: E402
        email, pwd = C.resolve_creds([])
        op = C.make_opener()
        C.login(op, email, pwd)
    except Exception as e:
        print('!! CRM 登录失败，退化为库价排序：%s' % e, file=sys.stderr)
        return {}

    import urllib.parse
    out = {}
    for m in models:
        qs = urllib.parse.urlencode({'productModel': m, 'start': 0, 'limit': 40})
        try:
            import urllib.request
            req = urllib.request.Request(C.crm_api() + '/line/findByPage?' + qs,
                                         headers={'User-Agent': 'Mozilla/5.0'})
            j = json.loads(op.open(req, timeout=40).read().decode('utf-8'))
        except Exception:
            continue
        rows = [r for r in j.get('results', [])
                if str(r.get('productModel') or '').strip() == m
                and r.get('valid') is True
                and isinstance(r.get('price'), (int, float))]
        if rows:
            rows.sort(key=lambda r: float(r.get('price')))
            out[m] = float(rows[0].get('price'))
    return out


# ---------------------------------------------------------------- 输出

def render(rows, limit, with_specs, real=None):
    if not rows:
        print('（无命中：换个关键词，或用 --cat1/--cat2 指定品类）')
        return
    real = real or {}
    if real:
        rows = sorted(rows, key=lambda x: (x['v'].get('model') not in real,
                                           real.get(x['v'].get('model'), 0)))
    shown = rows[:limit] if limit else rows
    if real:
        print('| # | CRM实时价 | 库价 | 型号 | 品牌 | 类型 | 名称 |')
        print('|---|---|---|---|---|---|---|')
    else:
        print('| # | 库价 | 型号 | 品牌 | 类型 | 名称 |')
        print('|---|---|---|---|---|---|')
    for i, r in enumerate(shown, 1):
        v = r['v']
        p = '—' if r['price'] is None else ('%.4g' % r['price'])
        kind = '项目机' if is_project_model(v) else '渠道'
        if real:
            rp = real.get(v.get('model'))
            rp = '未查到' if rp is None else ('%.4g' % rp)
            print('| %d | **%s** | %s | `%s` | %s | %s | %s |' % (
                i, rp, p, v.get('model'), v.get('brand') or '', kind,
                str(v.get('name') or '')[:40]))
        else:
            print('| %d | %s | `%s` | %s | %s | %s |' % (
                i, p, v.get('model'), v.get('brand') or '', kind,
                str(v.get('name') or '')[:44]))
    if with_specs:
        print()
        for i, r in enumerate(shown, 1):
            print('%d. `%s`' % (i, r['v'].get('model')))
            for s in spec_brief(r['v']):
                print('   - %s' % s)
    if limit and len(rows) > limit:
        print('\n（共命中 %d 条，只显示前 %d 条；用 --limit 0 看全部）' % (len(rows), limit))
    if real:
        print('\n> 实时价 = CRM `findByPage` 里该型号 `valid=True` 的最低标准价。'
              '**按这一列排序、按这一列报价**；库价列只留作对照。')
    else:
        print('\n> 库价只用于**粗筛**，绝对值不可信（实测比值 0.44~0.79，不稳定，'
              '不能乘系数折算）；**同一品类内排序也可能失真**。'
              '要确定谁最便宜，加 `--crm` 查实时价。')


def main():
    ap = argparse.ArgumentParser(description='品类比价：按价格升序出候选全量表（选型第一步）')
    ap.add_argument('words', nargs='*', help='关键词，多个取 AND（匹配 型号/名称/类目）')
    ap.add_argument('--cat1', help='限定一级类目（包含匹配）')
    ap.add_argument('--cat2', help='限定二级类目（包含匹配）')
    ap.add_argument('--form', nargs='+', default=None,
                    help='形态必须全部包含，如 --form 吸顶（匹配产品名称）')
    ap.add_argument('--exclude', nargs='+', default=None,
                    help='形态必须全部不包含，如 --exclude 嵌入式 面板')
    ap.add_argument('--limit', type=int, default=15, help='显示条数，0=全部（默认 15）')
    ap.add_argument('--specs', action='store_true', help='追加关键规格摘录，用于过硬指标筛')
    ap.add_argument('--include-halt', action='store_true', help='把停产型号也列出来')
    ap.add_argument('--json', action='store_true', help='输出 JSON')
    ap.add_argument('--crm', action='store_true',
                    help='对粗筛结果批量查 CRM 实时价，并按实时价重排（推荐）')
    ap.add_argument('--crm-top', type=int, default=30,
                    help='--crm 时对库价前多少条查实时价（默认 30）')
    ap.add_argument('--db', help='选型库 JSON 路径（默认读配置）')
    a = ap.parse_args()

    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

    db = load_db(a.db)
    rows = collect(db, a.words, a.cat1, a.cat2, a.form, a.exclude, a.include_halt)

    real = {}
    if a.crm:
        pool = rows[:a.crm_top] if a.crm_top else rows
        models = [r['v'].get('model') for r in pool]
        # 同名多物料行（如 E201 的两条报价）都要查，别只查第一个
        real = crm_lookup(models)
        got = sum(1 for v in real.values())
        print('> 已查 CRM 实时价：%d/%d 条命中\n' % (got, len(models)),
              file=sys.stderr)

    if a.json:
        out = []
        for r in (rows[:a.limit] if a.limit else rows):
            v = r['v']
            out.append({'model': v.get('model'), 'name': v.get('name'),
                        'brand': v.get('brand'), 'cat1': v.get('cat1'),
                        'cat2': v.get('cat2'), 'price_snapshot': r['price'],
                        'price_src': r['src'],
                        'crm_price': real.get(v.get('model')),
                        'project_model': is_project_model(v),
                        'lifecycle': lifecycle(v), 'specs': spec_brief(v)})
        print(json.dumps({'ok': True, 'hit': len(rows), 'items': out},
                         ensure_ascii=False, indent=2))
        return

    render(rows, a.limit, a.specs, real)


if __name__ == '__main__':
    main()
