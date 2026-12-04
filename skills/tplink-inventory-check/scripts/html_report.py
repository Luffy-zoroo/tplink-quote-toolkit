# -*- coding: utf-8 -*-
"""把库存 payload 渲染为单文件离线 HTML：总览 tab + 每个产品详情 tab。

标题不写死：取 payload["title"]（可由 inv_alias.py --title 传入），
默认「TP-LINK 产品库存核对」。
"""
import html
import json


def render(payload, out_path, title=None):
    data_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    title_esc = html.escape((title or payload.get("title") or "TP-LINK 产品库存核对").strip())

    HTML = r'''<!DOCTYPE html>
    <html lang="zh-CN">
    <head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>__TITLE__</title>
    <style>
    :root{
      --bg:#f4f6f9; --panel:#fff; --ink:#1f2733; --sub:#667085; --line:#e4e8ee;
      --brand:#1d4ed8; --brand-soft:#eef4ff;
      --ok:#0e9f6e; --ok-soft:#e8f8f1;
      --bad:#d92d20; --bad-soft:#fdecea;
      --warn:#dc6803; --warn-soft:#fff4e5;
      --block:#98a2b3; --block-soft:#f2f4f7;
    }
    *{box-sizing:border-box;margin:0;padding:0}
    body{font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;background:var(--bg);color:var(--ink);font-size:14px;line-height:1.5;padding:22px}
    .wrap{max-width:1280px;margin:0 auto}
    h1{font-size:22px;font-weight:700;letter-spacing:.2px}
    .meta{color:var(--sub);font-size:12px;margin-top:6px}
    .meta b{color:var(--ink)}
    .pill{display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;font-weight:600;margin-left:6px}
    .pill.bad{background:var(--bad-soft);color:var(--bad)}
    .pill.ok{background:var(--ok-soft);color:var(--ok)}
    .pill.warn{background:var(--warn-soft);color:var(--warn)}
    .pill.block{background:var(--block-soft);color:var(--block)}
    .pill.local{background:var(--brand-soft);color:var(--brand)}
    .cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin:20px 0}
    .card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
    .card .k{color:var(--sub);font-size:12px}
    .card .v{font-size:26px;font-weight:700;margin-top:2px}
    .card.bad .v{color:var(--bad)} .card.ok .v{color:var(--ok)} .card.warn .v{color:var(--warn)}
    .tabs{display:flex;gap:4px;overflow-x:auto;border-bottom:2px solid var(--line);padding-bottom:0;position:sticky;top:0;background:var(--bg);z-index:5}
    .tab{white-space:nowrap;padding:9px 13px;border:1px solid transparent;border-bottom:none;border-radius:8px 8px 0 0;background:transparent;color:var(--sub);cursor:pointer;font-size:13px;font-family:inherit}
    .tab:hover{background:#eaeef4;color:var(--ink)}
    .tab.active{background:var(--panel);border-color:var(--line);color:var(--brand);font-weight:700}
    .tab .dot{display:inline-block;width:6px;height:6px;border-radius:50%;margin-right:6px;vertical-align:middle}
    .panel{display:none;background:var(--panel);border:1px solid var(--line);border-top:none;border-radius:0 0 10px 10px;padding:18px}
    .panel.active{display:block}
    table{width:100%;border-collapse:collapse}
    th,td{text-align:left;padding:9px 10px;border-bottom:1px solid var(--line);font-size:13px}
    th{background:#f8fafc;color:var(--sub);font-weight:600;position:sticky;top:0}
    tr.clickable{cursor:pointer}
    tr.clickable:hover{background:#f5f8ff}
    td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
    .bar{height:7px;border-radius:4px;background:#eceff3;overflow:hidden;min-width:70px}
    .bar i{display:block;height:100%;border-radius:4px;background:var(--ok)}
    .bar.b i{background:var(--bad)}
    .dim{color:var(--sub)}
    tr.z{color:#98a2b3}
    .note{background:var(--warn-soft);border:1px solid #fedf89;border-radius:8px;padding:10px 12px;color:#93370d;font-size:13px;margin-bottom:14px}
    .summary{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;margin-bottom:16px}
    .box{border:1px solid var(--line);border-radius:8px;padding:10px 12px}
    .box .k{font-size:12px;color:var(--sub)}
    .box .v{font-size:20px;font-weight:700}
    .box.bad{background:var(--bad-soft);border-color:#fecdca} .box.bad .v{color:var(--bad)}
    .box.ok{background:var(--ok-soft);border-color:#a6f4c5} .box.ok .v{color:var(--ok)}
    .toolbar{display:flex;gap:8px;align-items:center;margin-bottom:12px;flex-wrap:wrap}
    .btn{border:1px solid var(--line);background:#fff;border-radius:7px;padding:6px 12px;cursor:pointer;font-size:13px;font-family:inherit;color:var(--ink)}
    .btn:hover{background:#f3f6fa}
    .btn.on{background:var(--brand);color:#fff;border-color:var(--brand)}
    .legend{font-size:12px;color:var(--sub);margin-left:auto}
    .hint{font-size:12px;color:var(--sub);margin:2px 0 12px}
    </style>
    </head>
    <body>
    <div class="wrap">
      <h1>__TITLE__</h1>
      <div class="meta" id="meta"></div>
      <div class="cards" id="cards"></div>
      <div class="tabs" id="tabs"></div>
      <div id="panels"></div>
    </div>
    <script>
    const DATA = __DATA__;
    const esc = s => String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
    const isBad = v => v.startsWith('缺') || v.includes('禁出仓');
    const pcls = v => isBad(v)?'bad':(v==='查量'?'warn':'ok');

    document.getElementById('meta').innerHTML =
      '数据时间：<b>'+esc(DATA.generated)+'</b> ｜ 登录：<b>'+esc(DATA.login)+'</b> ｜ 本办仓：'+esc(DATA.local.join('、'))+
      '<div class="hint">判断口径：<b>成品仓 / 中心仓 / 共享仓 = 有现货</b>；<b>借样仓（无实物）/ 暂停出货仓 = 不能出货</b>；'+
      '其他（如成品待处理仓）按不可发保守处理。数量为 CRM 账面量，不含订单占用与在途。</div>';

    const items = DATA.items;
    const bad = items.filter(x=>isBad(x.verdict));
    const totNeed = items.reduce((s,x)=>s+x.need,0);
    const totAvail = items.reduce((s,x)=>s+x.available,0);
    const totBlocked = items.reduce((s,x)=>s+x.blocked,0);
    document.getElementById('cards').innerHTML = [
      ['型号总数',items.length,''],['不满足',bad.length,'bad'],
      ['需求合计',totNeed,''],['可出货合计',totAvail,'ok'],['禁出仓库存',totBlocked,'warn']
    ].map(([k,v,c])=>'<div class="card '+c+'"><div class="k">'+k+'</div><div class="v">'+v+'</div></div>').join('');

    // tabs
    const tabsEl = document.getElementById('tabs');
    let h = '<button class="tab active" data-t="all">总览</button>';
    items.forEach((x,i)=>{
      h += '<button class="tab" data-t="p'+i+'"><span class="dot" style="background:'+
           (isBad(x.verdict)?'var(--bad)':'var(--ok)')+'"></span>'+esc(x.model)+
           ' <span class="dim">'+esc(x.verdict)+'</span></button>';
    });
    tabsEl.innerHTML = h;

    // panels
    const panelsEl = document.getElementById('panels');
    let ph = '<div class="panel active" id="panel-all">';
    ph += '<div class="note">⚠ 共 '+bad.length+' 个型号不满足：'+bad.map(x=>esc(x.model)+'（'+esc(x.verdict)+'）').join('、')+
          '。点击表格任意一行查看该型号的全部仓库明细。</div>';
    ph += '<table><thead><tr><th>型号</th><th>名称</th><th class="num">需求</th><th class="num">可出货</th>'+
          '<th class="num">不可发仓</th><th class="num">本办</th><th>结论</th><th class="num">可发率</th></tr></thead><tbody>';
    items.forEach((x,i)=>{
      const rate = x.need?Math.min(100,Math.round(x.available/x.need*100)):100;
      ph += '<tr class="clickable" data-go="p'+i+'"><td><b>'+esc(x.model)+'</b></td><td>'+esc(x.name)+'</td>'+
        '<td class="num">'+x.need+'</td><td class="num">'+x.available+'</td>'+
        '<td class="num dim">'+x.blocked+'</td><td class="num dim">'+x.local+'</td>'+
        '<td><span class="pill '+pcls(x.verdict)+'">'+esc(x.verdict)+'</span></td>'+
        '<td class="num"><div style="display:flex;align-items:center;gap:6px;justify-content:flex-end"><div class="bar '+
        (rate<100?'b':'')+'"><i style="width:'+rate+'%"></i></div>'+rate+'%</div></td></tr>';
    });
    ph += '</tbody></table></div>';

    items.forEach((x,i)=>{
      ph += '<div class="panel" id="panel-p'+i+'">';
      ph += '<h2 style="font-size:17px;margin-bottom:4px">'+esc(x.model)+' <span class="dim" style="font-size:13px;font-weight:400">'+esc(x.name)+'</span></h2>';
      if(x.note) ph += '<div class="note">'+esc(x.note)+'</div>';
      ph += '<div class="summary">'+
        '<div class="box"><div class="k">需求数量</div><div class="v">'+x.need+'</div></div>'+
        '<div class="box '+(isBad(x.verdict)?'bad':'ok')+'"><div class="k">可出货</div><div class="v">'+x.available+'</div></div>'+
        '<div class="box warn"><div class="k">禁出仓库存</div><div class="v">'+x.blocked+'</div></div>'+
        '<div class="box"><div class="k">本办仓</div><div class="v">'+x.local+'</div></div>'+
        '<div class="box '+(isBad(x.verdict)?'bad':'ok')+'"><div class="k">结论</div><div class="v" style="font-size:16px">'+esc(x.verdict)+'</div></div>'+
        '</div>';
      ph += '<div class="toolbar"><button class="btn on" data-f="all" data-i="'+i+'">全部仓 ('+x.warehouses.length+')</button>'+
            '<button class="btn" data-f="has" data-i="'+i+'">只看有货</button>'+
            '<span class="legend"><span class="pill ok">可发</span> 成品/中心/共享 ｜ <span class="pill block">不可发</span> 借样/暂停出货 ｜ <span class="pill local">本办</span></span></div>';
      ph += '<table><thead><tr><th>仓号</th><th>仓库别名</th><th class="num">账面数量</th><th>判定</th><th>占需求</th><th>生命周期</th></tr></thead><tbody>';
      x.warehouses.forEach(w=>{
        const pct = x.need?Math.round(w.qty/x.need*100):0;
        const pill = w.state==='yes'?'<span class="pill ok">可发</span>'
                   : w.state==='no'?'<span class="pill block">不可发</span>'
                   : '<span class="pill warn">待确认</span>';
        ph += '<tr class="'+(w.qty?'':'z')+'" data-i="'+i+'" data-qty="'+w.qty+'">'+
          '<td><b>'+esc(w.inv)+'</b>'+(w.local?' <span class="pill local">本办</span>':'')+'</td>'+
          '<td>'+esc(w.alias||'—')+'</td><td class="num">'+w.qty+'</td><td>'+pill+'</td>'+
          '<td><div class="bar '+(w.state==='yes'?'':'b')+'"><i style="width:'+Math.min(100,pct)+'%"></i></div></td>'+
          '<td class="dim">'+esc(w.lifeCycle||'')+'</td></tr>';
      });
      ph += '</tbody></table></div>';
    });
    panelsEl.innerHTML = ph;

    // tab switching
    function activate(t){
      document.querySelectorAll('.tab').forEach(b=>b.classList.toggle('active',b.dataset.t===t));
      document.querySelectorAll('.panel').forEach(p=>p.classList.toggle('active',p.id==='panel-'+t));
    }
    tabsEl.addEventListener('click',e=>{
      const b=e.target.closest('.tab'); if(b) activate(b.dataset.t);
    });
    panelsEl.addEventListener('click',e=>{
      const r=e.target.closest('tr[data-go]'); if(r){ activate(r.dataset.go); tabsEl.scrollLeft=0; }
      const f=e.target.closest('button[data-f]'); if(f){
        const i=f.dataset.i, mode=f.dataset.f;
        document.querySelectorAll('button[data-f][data-i="'+i+'"]').forEach(b=>b.classList.toggle('on',b===f));
        document.querySelectorAll('tr[data-i="'+i+'"]').forEach(tr=>{
          tr.style.display = (mode==='has' && tr.dataset.qty==='0') ? 'none' : '';
        });
      }
    });
    </script>
    </body>
    </html>
    '''

    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(HTML.replace("__TITLE__", title_esc).replace("__DATA__", data_json))
    return out_path
