# -*- coding: utf-8 -*-
"""自检：确认这套工具在「本机」真的能跑，以及「仓库」里没有不该有的东西。

用法：
    python 自检.py              # 全部检查
    python 自检.py --repo-only  # 只查仓库卫生（push 前用，不需要数据）

设计意图（2026-10-19）：
    本地跑得通 ≠ 同事拉下来跑得通。本机有配置文件、有数据、有 .pyc 缓存，
    这些都掩盖了「缺文件」「路径写死」的问题。所以这里分两组：
      A 组 · 代码卫生   —— 与数据无关，任何 clone 都该过
      B 组 · 运行能力   —— 依赖配置与数据，过不了说明数据没装对

只读检查，不修改任何文件。
退出码：0 全过 / 1 有 FATAL / 2 只有 WARN
"""
import io
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SCRIPT_DIR = os.path.join(ROOT, "skills", "tplink-quote-autofill", "scripts")
sys.path.insert(0, SCRIPT_DIR)
sys.path.insert(0, os.path.join(ROOT, "dealer-tool"))

FATAL, WARN, OK = [], [], []


def fatal(msg, hint=""):
    FATAL.append((msg, hint))


def warn(msg, hint=""):
    WARN.append((msg, hint))


def ok(msg):
    OK.append(msg)


def _mask_mail(s):
    """账号脱敏：liu***@tp-link.com.cn。自检输出会被人截图，不打印完整账号。"""
    s = str(s or "")
    if "@" in s:
        n, d = s.split("@", 1)
        return (n[:3] if len(n) > 3 else n) + "***@" + d
    return (s[:3] + "***") if len(s) > 3 else "***"


def _run_rel(p):
    return os.path.relpath(p, ROOT)


# ---------------------------------------------------------------- A 组
# 这些串一旦出现在仓库里，说明脱敏没做干净
FORBIDDEN = [
    (r"sales\.tp-link\.(net|com)", "内部 CRM 域名"),
    (r"dealer\.tp-link\.com\.cn", "合作伙伴平台域名"),
    (r"\b1[3-9]\d{9}\b", "手机号"),
    (r"[A-Za-z]:[\\/](?:lzy|Users[\\/]admin)", "本机绝对路径"),
    # 内部共享目录名：故意拆成两段拼接。
    # 检测器本身是公开代码，**把要检的敏感串原样写进来，等于自己泄露一次**。
    (r"工作在" + "南昌办", "内部共享目录名"),
]
# 注意：知识库站点（kbs.tp-link.com.cn）**不在上面的黑名单里，是故意的**。
# 2026-11-25 作者拍板：该站点只有内网能访问，地址公开无风险，已内置进
# skills/tplink-kbs-search/scripts/kbs.py 的 KBS_BASE_DEFAULT。
# 它的**账号密码**仍然绝不入库，那才是要防的东西。
# 除它之外再出现任何内网域名，都要当泄漏处理。
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "node_modules"}
SKIP_EXT = {".pyc", ".pyo", ".zip", ".xlsx", ".xls", ".png", ".jpg"}
# 本文件自己就写着这些模式串，跳过，否则每次都自报 1 处
SKIP_FILES = {"自检.py"}
# 已知可公开的：示例配置里的占位符说明、文档里讲"不要写域名"的段落
ALLOW_LINE = re.compile(r"内网域名|你的组织|本仓库不内置|<.*>|\$CRM_BASE|\$DEALER_BASE")


def _changed_sources():
    """工作区里改了的源文件 + CHANGELOG 本身有没有动。

    返回 (源文件集合, CHANGELOG 是否改动)；读不到 git 状态返回 None（跳过检查，不误报）。
    """
    try:
        out = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT,
                             capture_output=True, text=True,
                             encoding="utf-8").stdout
    except Exception:
        return None
    ext_ok = {".py", ".md", ".json", ".html", ".txt"}
    res, clog = set(), False
    for line in out.splitlines():
        if len(line) < 4:
            continue
        p = line[3:].strip().strip('"')
        if " -> " in p:                      # 重命名：取新名
            p = p.split(" -> ", 1)[1]
        if os.path.basename(p) == "CHANGELOG.md":
            clog = True
            continue
        if os.path.splitext(p)[1].lower() in ext_ok:
            res.add(p)
    return res, clog


def check_repo():
    print("\n[A] 代码卫生（push 到 GitHub 前必须全过）")
    print("-" * 62)
    hits = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            if os.path.splitext(fn)[1].lower() in SKIP_EXT or fn in SKIP_FILES:
                continue
            full = os.path.join(dirpath, fn)
            try:
                with io.open(full, encoding="utf-8", errors="replace") as fh:
                    for i, line in enumerate(fh, 1):
                        if ALLOW_LINE.search(line):
                            continue
                        for pat, why in FORBIDDEN:
                            if re.search(pat, line):
                                hits.append((_run_rel(full), i, why, line.strip()[:70]))
                                break
            except (OSError, UnicodeDecodeError):
                continue

    if hits:
        fatal("仓库里有 %d 处敏感串" % len(hits))
        for f, i, why, txt in hits[:12]:
            print("    %s:%d  [%s]  %s" % (f, i, why, txt))
        if len(hits) > 12:
            print("    …… 另有 %d 处" % (len(hits) - 12))
    else:
        ok("无内部 CRM/平台域名 / 手机号 / 本机路径 / 内部目录名")
        print("  OK   无内部 CRM/平台域名 / 手机号 / 本机路径 / 内部目录名"
              "（知识库站点地址为故意内置，不计入）")

    # 数据文件不能进版本库
    tracked = set()
    try:
        out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True,
                             text=True, encoding="utf-8").stdout
        tracked = set(out.splitlines())
    except Exception:
        warn("读不到 git 索引（不是 git 仓库？），跳过「数据文件是否入库」检查")
        print("  WARN 读不到 git 索引，跳过数据文件检查")

    leaked = [f for f in tracked
              if re.match(r"tplink_(?!.*items_nat).*\.json$", os.path.basename(f))
              or os.path.basename(f).endswith((".xlsx", ".xls"))]
    if leaked:
        fatal("数据文件被提交进仓库了：%s" % ", ".join(leaked[:5]))
        print("  FATAL 数据文件入库：%s" % ", ".join(leaked[:5]))
    elif tracked:
        ok("数据文件未入库（%d 个受版本控制文件）" % len(tracked))
        print("  OK   数据文件未入库（%d 个受版本控制文件）" % len(tracked))

    # tpkit_config 的 10 份副本必须一致
    import hashlib
    src = os.path.join(ROOT, "_shared", "tpkit_config.py")
    copies = [
        os.path.join(SCRIPT_DIR, "tpkit_config.py"),
        os.path.join(ROOT, "skills", "tplink-crm-readonly", "scripts", "tpkit_config.py"),
        os.path.join(ROOT, "skills", "tplink-weekly-report", "scripts", "tpkit_config.py"),
        os.path.join(ROOT, "skills", "tplink-crm-eol-check", "tpkit_config.py"),
        os.path.join(ROOT, "dealer-tool", "tpkit_config.py"),
    ]
    if os.path.exists(src):
        h0 = hashlib.md5(open(src, "rb").read()).hexdigest()
        bad = []
        for c in copies:
            if not os.path.exists(c):
                bad.append((_run_rel(c), "缺失"))
            elif hashlib.md5(open(c, "rb").read()).hexdigest() != h0:
                bad.append((_run_rel(c), "内容不一致"))
        if bad:
            fatal("tpkit_config.py 副本不同步：%s" % bad)
            print("  FATAL tpkit_config.py 副本不同步：")
            for f, why in bad:
                print("      %s  %s" % (f, why))
        else:
            ok("tpkit_config.py 5 份副本 md5 一致")
            print("  OK   tpkit_config.py 5 份副本 md5 一致")

    # CHANGELOG 要和改动一起提交（同事 pull 完只看这一页，不翻 git log）
    clog = os.path.join(ROOT, "CHANGELOG.md")
    if not os.path.exists(clog):
        warn("没有 CHANGELOG.md，同事 pull 完不知道这次改了什么",
             "新建 CHANGELOG.md，按「改了什么 + 你要不要动手」记一条")
        print("  WARN 缺少 CHANGELOG.md")
    else:
        changed = _changed_sources()
        if changed is None:
            ok("CHANGELOG.md 存在（读不到 git 状态，未校验是否同步更新）")
            print("  OK   CHANGELOG.md 存在")
        elif changed[0] and not changed[1]:
            warn("改了 %d 个源文件但 CHANGELOG.md 没动" % len(changed[0]),
                 "在 CHANGELOG.md 顶部加一条：" + "、".join(sorted(changed[0])[:4])
                 + ("…" if len(changed[0]) > 4 else ""))
            print("  WARN 改了 %d 个源文件但 CHANGELOG.md 没动" % len(changed[0]))
        else:
            ok("CHANGELOG.md 已随改动更新")
            print("  OK   CHANGELOG.md 已随改动更新")


# ---------------------------------------------------------------- B 组
def check_runtime():
    print("\n[B] 运行能力（本机装好没、数据对不对）")
    print("-" * 62)

    # Python 版本与依赖
    if sys.version_info < (3, 8):
        fatal("Python 版本过低：%s（需 3.8+）" % sys.version.split()[0])
        print("  FATAL Python 版本过低：%s" % sys.version.split()[0])
    else:
        ok("Python %s" % sys.version.split()[0])
        print("  OK   Python %s" % sys.version.split()[0])

    try:
        import openpyxl
        ok("openpyxl %s" % getattr(openpyxl, "__version__", "?"))
        print("  OK   openpyxl %s" % getattr(openpyxl, "__version__", "?"))
    except ImportError:
        fatal("没装 openpyxl，读写 xlsx 会失败", "pip install openpyxl")
        print("  FATAL 没装 openpyxl → pip install openpyxl")

    # 配置
    try:
        import tpkit_config as cfg
    except Exception as exc:
        fatal("tpkit_config 导入失败：%s" % exc)
        print("  FATAL tpkit_config 导入失败：%s" % exc)
        return

    used = cfg.config_file()
    print("  配置：%s" % (used or "(未找到配置文件，走默认路径)"))
    if not used:
        warn("没找到配置文件", "跑数据包里的 生成配置.py，或参考 config.example.json 手写")
        print("  WARN 没找到配置文件 → 跑数据包里的 生成配置.py")

    # CRM 凭据能不能解析出来（2026-12-04 补）
    # 背景：README 让用户把账号填进配置文件的 crm 段，但 crm_query.resolve_creds()
    # 当初只认 argv / 环境变量 / MEMORY.md —— 配置填了不生效，报「缺少凭据」（静默失败）。
    # 这里只做「能不能解析出来」的检查，不联网；要验真能登录，用 --login。
    try:
        crm_dir = os.path.join(ROOT, "skills", "tplink-crm-readonly", "scripts")
        if crm_dir not in sys.path:
            sys.path.insert(0, crm_dir)
        import crm_query as _cq

        src = who = None
        ce, cp = cfg.crm_creds()
        if ce and cp:
            src, who = "配置文件 crm 段", ce
        elif os.environ.get("TP_CRM_EMAIL") and os.environ.get("TP_CRM_PASSWORD"):
            src, who = "环境变量 TP_CRM_*", os.environ["TP_CRM_EMAIL"]
        else:
            me, mp = _cq._from_memory()
            if me and mp:
                src, who = "本机 MEMORY.md", me
        if src:
            ok("CRM 凭据可解析（来源：%s）" % src)
            print("  OK   CRM 凭据 来源=%s  账号=%s" % (src, _mask_mail(who)))
        else:
            warn("CRM 凭据一处都没配，查价/查库存会直接退出",
                 "在配置文件的 crm 段填 email/password，或设 TP_CRM_EMAIL / TP_CRM_PASSWORD")
            print("  WARN CRM 凭据未配置 → 配置文件的 crm 段填 email/password")

        # --login 时才真登一次（要联网，3~5 秒）
        if "--login" in sys.argv and src:
            em, pw = _cq.resolve_creds([])
            op = _cq.make_opener()
            who2, office = _cq.login(op, em, pw)
            ok("CRM 登录成功（%s / %s）" % (who2, office))
            print("  OK   CRM 登录成功：%s / %s" % (who2, office))
    except SystemExit as exc:
        warn("CRM 登录失败：%s" % exc, "账号密码或内网连通性有问题")
        print("  WARN CRM 登录失败：%s" % str(exc).splitlines()[0])
    except Exception as exc:
        warn("CRM 凭据检查跳过：%s" % exc)
        print("  WARN CRM 凭据检查跳过：%s" % exc)

    # 只读数据源：配了就必须在
    for key, label in (("kongbiao_json", "控标参数库"),
                       ("fw_spec_json", "防火墙规格")):
        v = cfg.path(key, must=False)
        if not v:
            warn("%s 未配置" % label, "选型/参数会退回官网抓取，覆盖少、慢")
            print("  WARN %s 未配置" % label)
        elif not os.path.exists(v):
            fatal("%s 路径已配置但文件不存在：%s" % (label, v),
                  "路径写错了，或数据包没拷到这个位置")
            print("  FATAL %s 文件不存在：%s" % (label, v))
        else:
            try:
                data = json.load(io.open(v, encoding="utf-8"))
                # 控标库是 list；防火墙规格是 dict，型号在 models 里
                if isinstance(data, dict) and isinstance(data.get("models"), (list, dict)):
                    n = len(data["models"])
                elif hasattr(data, "__len__"):
                    n = len(data)
                else:
                    n = 0
                ok("%s %d 条" % (label, n))
                print("  OK   %s %d 条" % (label, n))
            except Exception as exc:
                fatal("%s 读不了（JSON 坏了？）：%s" % (label, exc))
                print("  FATAL %s 读不了：%s" % (label, exc))

    # 选型库
    p = cfg.data_path("dealer_backup_json")
    configured = bool(cfg.path("dealer_backup_json", must=False))
    if not os.path.exists(p):
        if configured:
            fatal("选型库不存在：%s" % p,
                  "选型阶段做不了；从数据包拷 数据/2-选型库.json 到该位置")
            print("  FATAL 选型库不存在：%s" % p)
        else:
            fatal("选型库未配置，也就没有库：%s" % p,
                  "先跑数据包里的 生成配置.py 把路径指好，再把 数据/2-选型库.json 放进去")
            print("  FATAL 选型库未配置（当前是默认空目录）：%s" % p)
    else:
        try:
            d = json.load(io.open(p, encoding="utf-8"))
            ps = d.get("products") or {}
            meta = d.get("_meta") or {}
            ok("选型库 %d 条（更新于 %s）" % (len(ps), meta.get("updated") or meta.get("last_refresh") or "?"))
            print("  OK   选型库 %d 条（更新于 %s）"
                  % (len(ps), meta.get("updated") or meta.get("last_refresh") or "?"))
            if not any(r.get("siblings") for r in ps.values()):
                warn("选型库没有 siblings 字段（旧版数据）",
                     "跑 python dealer-tool/backup.py refresh --deep 补齐同系列信息")
                print("  WARN 选型库是旧版（无同系列信息）")
        except Exception as exc:
            fatal("选型库读不了（JSON 坏了）：%s" % exc)
            print("  FATAL 选型库读不了：%s" % exc)

    # 交付门禁（反馈闭环）
    # 缺了不会让填表跑不了（脚本会自动降级），但「交付后强制要反馈」就失效了，
    # 开源项目最怕的就是这个——用的人多、提意见的少。所以报 WARN 不报 OK。
    g = os.path.join(SCRIPT_DIR, "deliver_gate.py")
    if not os.path.exists(g):
        warn("缺 deliver_gate.py —— 反馈闭环不生效（填表仍可用）")
        print("  WARN   %-18s 缺失，交付后不会强制要反馈" % "交付门禁")
    else:
        try:
            r = subprocess.run([sys.executable, "-X", "utf8", g, "status"],
                               cwd=SCRIPT_DIR, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=30)
            if r.returncode == 0:
                ok("交付门禁可用")
                print("  OK   %-18s 交付后强制要反馈，未确认不许进下一段" % "交付门禁")
            else:
                warn("交付门禁跑不起来：%s" % (r.stderr or "")[:100])
                print("  WARN   %-18s 跑不起来" % "交付门禁")
        except Exception as exc:
            warn("交付门禁异常：%s" % exc)
            print("  WARN   %-18s 异常：%s" % ("交付门禁", exc))

    # 三项自测
    if not os.path.isdir(SCRIPT_DIR):
        fatal("技能脚本目录不存在：%s" % SCRIPT_DIR)
        print("  FATAL 技能脚本目录不存在")
        return
    for t in ("autofill_quote", "nat_classify", "capacity_check"):
        f = os.path.join(SCRIPT_DIR, t + ".py")
        if not os.path.exists(f):
            fatal("缺脚本 %s.py" % t)
            print("  FATAL 缺脚本 %s.py" % t)
            continue
        try:
            r = subprocess.run([sys.executable, "-X", "utf8", f, "--selftest"],
                               cwd=SCRIPT_DIR, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=180)
            tail = (r.stdout or "").strip().splitlines()
            line = tail[-1] if tail else "(无输出)"
            if r.returncode == 0 and "通过" in line:
                ok("%s --selftest" % t)
                print("  OK   %-18s %s" % (t, line))
            else:
                fatal("%s --selftest 未通过：%s" % (t, line or (r.stderr or "")[:120]))
                print("  FATAL %-17s %s" % (t, line))
        except subprocess.TimeoutExpired:
            fatal("%s --selftest 超时" % t)
            print("  FATAL %s --selftest 超时" % t)


def check_pricing_default():
    try:
        sys.path.insert(0, SCRIPT_DIR)
        import tpkit_config as cfg
        v = cfg.pricing_default()
    except Exception:
        return
    if v:
        print("\n  定价默认策略：%s" % v)
    else:
        print("\n  定价默认策略：未配置 → 每次报价都会问你")


def main():
    repo_only = "--repo-only" in sys.argv
    print("=" * 62)
    print("TP-LINK 清单工作流 · 自检")
    print("仓库：%s" % ROOT)
    print("=" * 62)

    check_repo()
    if not repo_only:
        check_runtime()
        check_pricing_default()

    print("\n" + "=" * 62)
    print("结论：OK %d 项 / WARN %d 项 / FATAL %d 项"
          % (len(OK), len(WARN), len(FATAL)))
    if FATAL:
        print("\n必须先解决（FATAL）：")
        for m, h in FATAL:
            print("  • %s" % m)
            if h:
                print("    → %s" % h)
    if WARN:
        print("\n建议处理（WARN）：")
        for m, h in WARN:
            print("  • %s" % m)
            if h:
                print("    → %s" % h)
    if not FATAL and not WARN:
        print("\n全部通过，可以交付。")
    elif not FATAL:
        print("\n没有阻断问题，可以跑；WARN 项按需处理。")
    print("=" * 62)
    return 1 if FATAL else (2 if WARN else 0)


if __name__ == "__main__":
    sys.exit(main())
