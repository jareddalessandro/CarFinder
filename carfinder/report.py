"""HTML report (saved to disk) and the shorter HTML email body."""
import re
from html import escape

from . import analyze

CSS = """
:root { --bg:#f4f5f7; --card:#fff; --text:#15191e; --muted:#5f6b7a; --faint:#8a95a3; --line:#e4e7ec;
  --accent:#1f6feb; --good:#137333; --good-bg:#e5f4ea; --warn:#8a5a00; --warn-bg:#fff2cc;
  --bad:#c5221f; --bad-bg:#fce8e6; --chip:#eef1f5; --hyundai:#0b5cad; --kia:#bb162b;
  --shadow:0 1px 2px rgba(16,24,40,.06), 0 1px 3px rgba(16,24,40,.08); }
@media (prefers-color-scheme: dark) { :root { --bg:#0e1116; --card:#161b22; --text:#e8ebef;
  --muted:#9aa5b1; --faint:#6e7781; --line:#2a313a; --accent:#58a6ff; --good:#3fb950; --good-bg:#12321c;
  --warn:#d29922; --warn-bg:#33290f; --bad:#f85149; --bad-bg:#3a1416; --chip:#21262d;
  --hyundai:#4c9aff; --kia:#ff6b81; --shadow:none; } }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--text);
  font:14px/1.45 -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
main { max-width:1100px; margin:0 auto; padding:28px 16px 64px; }
h1 { font-size:26px; margin:0 0 4px; letter-spacing:-.01em; }
h2 { font-size:19px; margin:36px 0 4px; letter-spacing:-.01em; scroll-margin-top:64px; }
.section-sub { color:var(--muted); margin:0 0 14px; }
h3.group { font-size:15px; margin:22px 0 10px; color:var(--muted); text-transform:uppercase; letter-spacing:.04em; }
.sub { color:var(--muted); }
a { color:var(--accent); text-decoration:none; } a:hover { text-decoration:underline; }
.demo { background:var(--warn-bg); color:var(--warn); padding:10px 14px; border-radius:8px; margin:14px 0 0; font-weight:600; }

/* summary tiles */
.stats { display:grid; grid-template-columns:repeat(auto-fit,minmax(160px,1fr)); gap:12px; margin-top:18px; }
.stat { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:14px 16px; box-shadow:var(--shadow); }
.stat b { display:block; font-size:24px; letter-spacing:-.01em; font-variant-numeric:tabular-nums; }
.stat span { color:var(--muted); font-size:12px; }
.stat.hero { grid-column:span 2; border-color:var(--good); }
.stat.hero .trim { font-size:18px; font-weight:700; }
.stat.hero .price { font-size:24px; font-weight:800; color:var(--good); }

/* filter pills */
.filters { position:sticky; top:0; z-index:5; background:var(--bg); padding:10px 0; margin-top:18px;
  display:flex; flex-wrap:wrap; gap:8px; border-bottom:1px solid var(--line); }
.filters button { font:inherit; font-size:13px; border:1px solid var(--line); background:var(--card); color:var(--text);
  border-radius:999px; padding:5px 12px; cursor:pointer; }
.filters button.on { background:var(--text); color:var(--bg); border-color:var(--text); }
.filters .sep { width:1px; background:var(--line); margin:2px 4px; }

/* listing cards */
.cards { display:flex; flex-direction:column; gap:12px; }
.car { position:relative; display:grid; grid-template-columns:168px 1fr auto; gap:18px; align-items:start;
  background:var(--card); border:1px solid var(--line); border-left:4px solid var(--hyundai);
  border-radius:12px; padding:14px; box-shadow:var(--shadow); }
.car.kia { border-left-color:var(--kia); }
.car .rank { position:absolute; top:-9px; left:-9px; background:var(--text); color:var(--bg); font-weight:700;
  font-size:12px; border-radius:999px; min-width:26px; height:26px; display:grid; place-items:center; padding:0 6px; }
.photo { width:168px; height:112px; border-radius:8px; object-fit:cover; background:var(--chip); display:block; }
.photo.ph { display:grid; place-items:center; color:var(--faint); font-weight:700; font-size:13px; }
.eyebrow { font-size:12px; font-weight:600; color:var(--muted); text-transform:uppercase; letter-spacing:.04em; }
.eyebrow .make { color:var(--hyundai); } .kia .eyebrow .make { color:var(--kia); }
.trim { font-size:22px; font-weight:750; line-height:1.2; margin:2px 0 6px; letter-spacing:-.01em; }
.trim a { color:var(--text); } .trim a:hover { color:var(--accent); text-decoration:none; }
.meta { color:var(--muted); font-size:13px; margin-top:6px; }
.meta b { color:var(--text); font-weight:600; }
.reasons { font-size:13px; color:var(--muted); margin-top:4px; }
.warnline { font-size:12px; color:var(--warn); margin-top:4px; }
.vin { font-size:11px; color:var(--faint); margin-top:6px; font-family:ui-monospace, Consolas, monospace; }
.pricebox { text-align:right; min-width:170px; }
.price { font-size:30px; font-weight:800; letter-spacing:-.02em; font-variant-numeric:tabular-nums; line-height:1.1; }
.was { color:var(--faint); text-decoration:line-through; font-size:14px; }
.delta { display:inline-block; margin-top:6px; font-size:13px; font-weight:700; padding:2px 8px; border-radius:6px; }
.delta.good { background:var(--good-bg); color:var(--good); } .delta.bad { background:var(--bad-bg); color:var(--bad); }
.delta.muted { background:var(--chip); color:var(--muted); }
.small { font-size:12px; color:var(--muted); margin-top:4px; }
.btn { display:inline-block; margin-top:10px; padding:6px 12px; border-radius:8px; background:var(--accent); color:#fff;
  font-weight:600; font-size:13px; } .btn:hover { text-decoration:none; opacity:.9; }
.chip { display:inline-block; padding:2px 9px; border-radius:999px; font-size:12px; font-weight:600;
  background:var(--chip); color:var(--muted); margin:2px 4px 2px 0; white-space:nowrap; }
.chip.good { background:var(--good-bg); color:var(--good); } .chip.warn { background:var(--warn-bg); color:var(--warn); }
.chip.solid { background:var(--text); color:var(--bg); }
.score { font-size:12px; color:var(--faint); margin-top:6px; }

/* tables */
.wrap { overflow-x:auto; background:var(--card); border:1px solid var(--line); border-radius:12px; box-shadow:var(--shadow); }
table { border-collapse:collapse; width:100%; }
th, td { padding:9px 12px; border-bottom:1px solid var(--line); text-align:left; vertical-align:middle; white-space:nowrap; }
th { font-size:12px; color:var(--muted); font-weight:600; background:var(--card); position:sticky; top:0; }
table.sortable th { cursor:pointer; } table.sortable th:hover { color:var(--text); }
tr:last-child td { border-bottom:0; }
td.num { text-align:right; font-variant-numeric:tabular-nums; }
td.t-trim { font-weight:700; font-size:15px; } td.t-price { font-weight:800; font-size:15px; }
.good { color:var(--good); } .bad { color:var(--bad); } .muted { color:var(--muted); }

/* scout */
.card { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:14px 18px; margin-bottom:12px; box-shadow:var(--shadow); }
.card h3 { margin:0 0 8px; font-size:15px; }
ul.plain { margin:0; padding-left:18px; } ul.plain li { margin:6px 0; }
details summary { cursor:pointer; font-weight:600; margin:10px 0; }
.empty { color:var(--muted); background:var(--card); border:1px dashed var(--line); border-radius:12px; padding:18px; }

@media (max-width: 760px) {
  .car { grid-template-columns:1fr; gap:10px; }
  .photo { width:100%; height:180px; }
  .pricebox { text-align:left; display:flex; flex-wrap:wrap; align-items:baseline; gap:4px 12px; }
  .pricebox .btn { margin-top:4px; }
  .stat.hero { grid-column:span 1; }
}
"""

JS = """
document.querySelectorAll('table.sortable th').forEach((th, i) => th.addEventListener('click', () => {
  const tb = th.closest('table').tBodies[0]; const asc = th.dataset.asc !== '1'; th.dataset.asc = asc ? '1' : '0';
  const key = r => { const c = r.cells[i]; const v = c.dataset.v ?? c.innerText; const n = parseFloat(v); return isNaN(n) ? v.toLowerCase() : n; };
  [...tb.rows].sort((a, b) => { const x = key(a), y = key(b); return (x > y ? 1 : x < y ? -1 : 0) * (asc ? 1 : -1); }).forEach(r => tb.appendChild(r));
}));
const state = { model: 'all', cond: 'all' };
function applyFilters() {
  document.querySelectorAll('[data-model]').forEach(el => {
    const ok = (state.model === 'all' || el.dataset.model === state.model) &&
               (state.cond === 'all' || el.dataset.cond === state.cond);
    el.style.display = ok ? '' : 'none';
  });
  document.querySelectorAll('[data-group]').forEach(el => {
    el.style.display = state.model === 'all' || el.dataset.group === state.model ? '' : 'none';
  });
}
document.querySelectorAll('.filters button').forEach(b => b.addEventListener('click', () => {
  state[b.dataset.kind] = b.dataset.val;
  document.querySelectorAll(`.filters button[data-kind="${b.dataset.kind}"]`).forEach(x => x.classList.toggle('on', x === b));
  applyFilters();
}));
"""


def money(v):
    return f"${v:,.0f}" if v is not None else "—"


def e(v):
    return escape(str(v)) if v is not None else ""


def link(url, text):
    if not url:
        return e(text)
    return f'<a href="{e(url)}" target="_blank" rel="noopener">{e(text)}</a>'


def display_trim(r):
    """'Hybrid SEL Premium' -> 'SEL Premium' (the Hybrid/Gas chip says it)."""
    t = re.sub(r"\bhybrid\b", "", r["trim"] or "", flags=re.I)
    return " ".join(t.split()) or r["trim"] or "(trim not listed)"


def model_slug(r):
    """Filter-pill key: one per configured search (so 2025 gas and 2027 hybrid
    Tellurides can be viewed separately)."""
    return re.sub(r"[^a-z0-9]+", "-", (r.get("search") or r["model"]).lower()).strip("-")


def top_by_search(results, cfg, n):
    """Split the top n evenly between the configured searches, so cheap used
    gas cars can't crowd the hybrids out. Returns [(label, rows)]."""
    labels = [analyze.search_label(s, cfg) for s in cfg["searches"]]
    each = max(1, -(-n // len(labels)))
    groups = [(label, [r for r in results if r.get("search") == label][:each]) for label in labels]
    return [(label, rows) for label, rows in groups if rows]


COND_LABEL = {"new": "New", "used": "Used", "cpo": "Certified pre-owned"}


def status_chips(r, first_run):
    out = []
    if r["is_new"] and not first_run:
        out.append('<span class="chip solid">New listing</span>')
    if r["price_drop"]:
        out.append(f'<span class="chip good">▼ {money(r["price_drop"])} price cut</span>')
    if r["price_rise"]:
        out.append(f'<span class="chip warn">▲ {money(r["price_rise"])}</span>')
    out.append('<span class="chip">Hybrid</span>' if r["is_hybrid"] else
               '<span class="chip">Gas</span>' if r["is_hybrid"] is False else
               '<span class="chip warn">Hybrid?</span>')
    out.append('<span class="chip">AWD</span>' if r["is_awd"] else
               '<span class="chip warn">AWD?</span>')
    if r["condition"] != "new" and r.get("accidents") == 0:
        owners = r.get("owners")
        out.append('<span class="chip good">No accidents'
                   + (f' · {owners} owner{"s" if owners != 1 else ""}' if owners else '') + '</span>')
    return "".join(out)


def median_delta(r):
    if r["pct_below"] is None:
        return '<span class="delta muted">no comparables yet</span>'
    if abs(r["pct_below"]) < 0.5:
        return '<span class="delta muted">at market median</span>'
    cls = "good" if r["pct_below"] > 0 else "bad"
    word = "below" if r["pct_below"] > 0 else "above"
    return f'<span class="delta {cls}">{abs(r["pct_below"]):.1f}% {word} market</span>'


def car_card(r, rank=None, first_run=False):
    kia = " kia" if r["make"].lower() == "kia" else ""
    placeholder = f'<div class="photo ph">{e(r["make"])} {e(r["model"])}</div>'
    photo = (f'<img class="photo" loading="lazy" src="{e(r["photo"])}" alt="" '
             f'onerror="this.removeAttribute(\'src\')">' if r["photo"] else placeholder)
    miles = "" if r["condition"] == "new" or r["miles"] is None else f" · <b>{r['miles']:,}</b> mi"
    where = ", ".join(x for x in (r["city"], r["state"]) if x)
    dist = f" · <b>{r['distance']:,}</b> mi away" if r["distance"] is not None else ""
    days = f" · on market <b>{r['days_listed']}</b> days" if r["days_listed"] is not None else ""
    warn = "".join(f'<div class="warnline">⚠ {e(n)}</div>' for n in r["notes"]
                   if "unclear" in n or "not confirmed" in n or "clean title" in n)
    reasons = f'<div class="reasons">{e(" · ".join(r["reasons"]))}</div>' if r["reasons"] else ""
    was = f'<div class="was">{money(r["prev_price"])}</div>' if r["price_drop"] else ""
    msrp = ""
    if r.get("msrp"):
        pct = r.get("msrp_pct")
        tail = f" · {abs(pct):.1f}% {'under' if pct >= 0 else 'over'}" if pct is not None and r["condition"] == "new" else ""
        msrp = f'<div class="small">Base MSRP {money(r["msrp"])}{tail}</div>'
    median = (f'<div class="small">Market median {money(r["median"])} ({r["comp_count"]:,} {e(r["comp_basis"])})</div>'
              if r["median"] else "")
    carfax = (f' · <a href="{e(r["carfax"])}" target="_blank" rel="noopener">Carfax</a>'
              if r.get("carfax") and r["condition"] != "new" else "")
    return f"""<article class="car{kia}" data-model="{model_slug(r)}" data-cond="{'new' if r['condition'] == 'new' else 'used'}">
{f'<div class="rank">#{rank}</div>' if rank else ''}
<div>{f'<a href="{e(r["url"])}" target="_blank" rel="noopener">{photo}</a>' if r["url"] else photo}</div>
<div>
  <div class="eyebrow">{r['year']} · <span class="make">{e(r['make'])} {e(r['model'])}</span> · {COND_LABEL[r['condition']]}</div>
  <div class="trim">{link(r['url'], display_trim(r))}</div>
  <div>{status_chips(r, first_run)}</div>
  {reasons}{warn}
  <div class="meta"><b>{e(r['dealer'])}</b> · {e(where)}{dist}{miles}{days}</div>
  <div class="vin">VIN {e(r['vin'])}{carfax}</div>
</div>
<div class="pricebox">
  <div class="price">{money(r['price'])}</div>{was}
  <div>{median_delta(r)}</div>
  {msrp}{median}
  <div class="score">deal score {r['score']:.1f}</div>
  {f'<a class="btn" href="{e(r["url"])}" target="_blank" rel="noopener">View listing →</a>' if r['url'] else ''}
</div>
</article>"""


def card_list(rows, ranked=False, first_run=False):
    if not rows:
        return '<div class="empty">Nothing here.</div>'
    return '<div class="cards">' + "".join(
        car_card(r, i + 1 if ranked else None, first_run) for i, r in enumerate(rows)) + "</div>"


def all_table(rows):
    body = []
    for r in rows:
        miles = "" if r["condition"] == "new" or r["miles"] is None else f"{r['miles']:,}"
        pct = r["pct_below"]
        pct_cell = (f'<td class="num {"good" if pct > 0 else "bad" if pct < 0 else "muted"}" data-v="{pct}">'
                    f'{pct:+.1f}%</td>' if pct is not None else '<td class="num muted" data-v="-999">—</td>')
        msrp_pct = r.get("msrp_pct")
        msrp_cell = (f'<td class="num" data-v="{msrp_pct}">{msrp_pct:+.1f}%</td>'
                     if msrp_pct is not None and r["condition"] == "new" else '<td class="num muted" data-v="-999">—</td>')
        flags = ("⚠ " if r["is_hybrid"] is None or r["is_awd"] is None else "") + (
            "▼ " if r["price_drop"] else "")
        body.append(f"""<tr data-model="{model_slug(r)}" data-cond="{'new' if r['condition'] == 'new' else 'used'}">
<td class="t-trim">{flags}{link(r['url'], display_trim(r))}</td><td>{r['year']} {e(r['model'])}</td>
<td>{COND_LABEL[r['condition']] if r['condition'] != 'cpo' else 'CPO'}</td>
<td class="num t-price" data-v="{r['price']}">{money(r['price'])}</td>{pct_cell}{msrp_cell}
<td class="num" data-v="{r['miles'] or 0}">{miles}</td>
<td>{e(r['dealer'])}<span class="muted"> · {e(r['city'])} {e(r['state'])}</span></td>
<td class="num" data-v="{r['distance'] if r['distance'] is not None else 99999}">{r['distance'] if r['distance'] is not None else '—'}</td>
<td class="num" data-v="{r['days_listed'] if r['days_listed'] is not None else -1}">{r['days_listed'] if r['days_listed'] is not None else '—'}</td>
<td class="num" data-v="{r['score']}">{r['score']:.1f}</td></tr>""")
    return f"""<div class="wrap"><table class="sortable"><thead><tr>
<th>Trim</th><th>Year / model</th><th>Condition</th><th>Price</th><th>Below market</th><th>Under MSRP</th>
<th>Miles</th><th>Dealer</th><th>Distance</th><th>Days listed</th><th>Score</th>
</tr></thead><tbody>{''.join(body)}</tbody></table></div>"""


def scout_section(scout):
    if not scout:
        return '<div class="empty">AI scout is turned off.</div>'
    data, day, fresh = scout["data"], scout["day"], scout["fresh"]
    if data.get("error"):
        return f'<div class="card bad">AI scout: {e(data["error"])}</div>'
    head = f'<p class="section-sub">From {e(data.get("model"))} web search on {e(day)}' + (
        "" if fresh else " (cached from an earlier run)") + ". Verify details with the dealer.</p>"

    def items(key, title, fmt):
        rows = [x for x in data.get(key) or [] if isinstance(x, dict)]
        if not rows:
            return ""
        lis = "".join(f"<li>{fmt(x)} {link(x.get('source_url'), 'source') if x.get('source_url') else ''}</li>"
                      for x in rows)
        return f'<div class="card"><h3>{title}</h3><ul class="plain">{lis}</ul></div>'

    def incentive(x):
        bits = [f"<b>{e(x.get('model'))} {e(x.get('years'))}</b>"]
        if x.get("amount"):
            bits.append(f'<span class="chip good">{e(x["amount"])}</span>')
        if x.get("type"):
            bits.append(f'<span class="chip">{e(x["type"])}</span>')
        bits.append(e(x.get("summary")))
        if x.get("expires"):
            bits.append(f'<span class="muted">· expires {e(x["expires"])}</span>')
        if x.get("region"):
            bits.append(f'<span class="muted">· {e(x["region"])}</span>')
        return " ".join(bits)

    body = head
    body += items("incentives", "Manufacturer incentives", incentive)
    body += items("dealer_deals", "Advertised dealer deals", lambda x: (
        f"<b>{e(x.get('vehicle'))}</b> <b class='good'>{e(x.get('price'))}</b> — {e(x.get('dealer'))}, "
        f"{e(x.get('location'))}. {e(x.get('summary'))}"))
    body += items("price_paid", "What people are paying",
                  lambda x: f"<b>{e(x.get('vehicle'))}</b>: {e(x.get('summary'))}")
    body += items("notes", "Market notes", lambda x: e(x.get("summary")))
    if data.get("raw_text"):
        body += f'<div class="card"><pre style="white-space:pre-wrap">{e(data["raw_text"])}</pre></div>'
    return body


def comparison_section(rows):
    if not rows:
        return '<div class="empty">Not enough new listings across model years to compare yet.</div>'
    years = sorted({y for r in rows for y in r["years"]})
    head = "".join(f"<th class='num'>{y} median</th><th class='num'>{y} lowest</th>" for y in years)
    body = []
    for r in rows:
        cells = []
        for y in years:
            c = r["years"].get(y)
            gas = ' <span class="muted">gas</span>' if c and c["gas"] else ""
            cells.append(f'<td class="num t-price">{money(c["median"])}{gas}</td>'
                         f'<td class="num">{money(c["min"])} <span class="muted">({c["count"]})</span></td>'
                         if c else "<td>—</td><td>—</td>")
        have = sorted(r["years"])
        first, last = r["years"][have[0]], r["years"][have[-1]]
        d = last["median"] - first["median"]
        diff = (f'<td class="num {"bad" if d > 0 else "good"}"><b>{"+" if d >= 0 else "−"}{money(abs(d))}</b>'
                f' <span class="muted">{have[-1]} vs {have[0]}</span></td>')
        trim = " ".join("-".join(p.upper() if len(p) <= 3 else p.capitalize() for p in w.split("-"))
                        for w in r["trim"].split())
        body.append(f"<tr><td class='t-trim'>{e(trim)} <span class='muted'>{e(r['model'])}</span></td>"
                    f"{''.join(cells)}{diff}</tr>")
    return (f'<div class="wrap"><table><thead><tr><th>Trim (new)</th>{head}'
            f'<th class="num">Newer year costs</th></tr></thead><tbody>{"".join(body)}</tbody></table></div>')


def coverage_section(ctx):
    fs = ctx["fetch_stats"]
    lis = []
    for s in fs["searches"]:
        total = f" of {s['total']:,}" if s["total"] is not None else ""
        state = "complete" if s["complete"] else "partial (page cap or budget)"
        series = ""
        if s.get("series") is not None:
            names = sorted({re.split(r"\s\d+dr\b|\s\(", n, maxsplit=1)[0] for n in s["series"]})
            series = f"<br><span class='muted'>Series fetched: {e(', '.join(names)) or 'none matched'}</span>"
        lis.append(f"<li><b>{e(s['label'])}</b>: fetched {s['rows']:,}{total} listings — {state}{series}</li>")
    rejects = ", ".join(f"{k}: {v}" for k, v in ctx["rejects"].most_common()) or "none"
    cached = " (reused today's earlier fetch)" if fs.get("cached") else ""
    market_note = (f"Market medians: whole market within the radius, including cars over your price cap, "
                   f"last priced {e(ctx['market_day'])}." if ctx.get("market_day") else
                   "Market medians: from today's listings only (whole-market pricing hasn't run yet).")
    return f"""<div class="card"><ul class="plain">{''.join(lis)}</ul>
<p>auto.dev calls this run: <b>{fs['calls']}</b>{cached} (daily allowance {fs['allowance']}) ·
this month: <b>{ctx['month_calls']}</b> of {ctx['monthly_budget']} budget.</p>
<p>Listings fetched: {ctx['fetched']:,} · unique VINs: {ctx['unique']:,} · matched your filters: {len(ctx['results']):,}</p>
<p>{market_note}</p>
<p class="muted">Filtered out — {e(rejects)}</p></div>"""


def filter_bar(results):
    models = sorted({(model_slug(r), r.get("search") or r["model"]) for r in results})
    if not results:
        return ""
    btn = lambda kind, val, label, on=False: (
        f'<button data-kind="{kind}" data-val="{val}" class="{"on" if on else ""}">{e(label)}</button>')
    parts = [btn("model", "all", "All searches", True)] + [btn("model", s, m) for s, m in models]
    parts += ['<span class="sep"></span>', btn("cond", "all", "New + used", True),
              btn("cond", "new", "New only"), btn("cond", "used", "Used / CPO")]
    return f'<div class="filters">{"".join(parts)}</div>'


def best_verified(results):
    # is_hybrid False only survives the filters on gas-allowed searches.
    return next((r for r in results if r["is_hybrid"] is not None and r["is_awd"]), None)


def render_report(ctx):
    cfg, results = ctx["cfg"], ctx["results"]
    first_run = ctx["first_run"]
    new = [r for r in results if r["is_new"]]
    drops = [r for r in results if r["price_drop"]]
    unverified = sum(1 for r in results if r["is_hybrid"] is None or r["is_awd"] is None)
    best = best_verified(results)
    changes = sorted({r["vin"]: r for r in drops + new}.values(), key=lambda r: (-r["score"], r["price"]))
    if first_run:
        changes_html = '<div class="empty">First run — everything is new. New listings and price cuts are tracked from the next run on.</div>'
    elif changes:
        changes_html = card_list(changes, first_run=first_run)
    else:
        changes_html = '<div class="empty">No new listings or price drops since the last run.</div>'
    vehicles = " · ".join(f"{'/'.join(map(str, s['years']))} {s['make']} {s['model']}"
                          f"{' Hybrid' if analyze.wants_hybrid(s, cfg) else ' (gas)'}" for s in cfg["searches"])
    filters = ["AWD"] if cfg["filters"]["awd_only"] else []
    hero = (f'<div class="stat hero"><span>Top verified deal</span><div class="trim">{e(best["year"])} '
            f'{e(best["model"])} {e(display_trim(best))}</div><div class="price">{money(best["price"])}</div>'
            f'<span>{e(best["dealer"])} · {e(best["city"])} {e(best["state"])}</span></div>') if best else ""
    top_n = cfg["report"]["top_n"]
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CarFinder — {e(ctx['today'])}</title><style>{CSS}</style></head><body><main>
<h1>CarFinder deals</h1>
<div class="sub">{e(ctx['today'])} · {e(vehicles)}{e(''.join(' · ' + x for x in filters))} · within {cfg['location']['radius_miles']} mi of {e(cfg['location']['zip'])}</div>
{'<div class="demo">DEMO DATA — generated offline from sample listings, not real inventory.</div>' if ctx.get('demo') else ''}
<div class="stats">
{hero}
<div class="stat"><b>{len(results):,}</b><span>matching listings</span></div>
<div class="stat"><b>{money(min((r['price'] for r in results), default=None))}</b><span>lowest price</span></div>
<div class="stat"><b>{0 if first_run else len(new)}</b><span>new since last run</span></div>
<div class="stat"><b>{len(drops)}</b><span>price cuts</span></div>
<div class="stat"><b>{unverified}</b><span>need hybrid/AWD check</span></div>
</div>
{filter_bar(results)}
<h2>New listings &amp; price cuts</h2><p class="section-sub">Since the last run.</p>{changes_html}
<h2>Top deals</h2>
<p class="section-sub">Best {-(-top_n // len(cfg['searches']))} per search, ranked by deal score: % below the median
price of comparable listings (same model, year, trim and new/used, across the whole market within your radius),
plus small bonuses for long time on the market and price cuts.{
' Listings priced above their market median are hidden.' if cfg['filters']['hide_above_market'] else ''}</p>
{''.join(f'<h3 class="group" data-group="{model_slug({"search": label})}">{e(label)}</h3>'
         + card_list(rows, ranked=True, first_run=first_run)
         for label, rows in top_by_search(results, cfg, top_n)) or card_list([])}
<h2>AI scout: incentives &amp; deals</h2>{scout_section(ctx['scout'])}
<h2>Model-year pricing</h2><p class="section-sub">New cars only, median price by trim. Red = the newer year costs more.</p>
{comparison_section(ctx['comparison'])}
<h2>All {len(results):,} matching listings</h2><p class="section-sub">Click a column header to sort.</p>
{all_table(results) if results else '<div class="empty">No matching listings.</div>'}
<h2>Coverage</h2>{coverage_section(ctx)}
<p class="muted">Listings: auto.dev · Hybrid/AWD verification: NHTSA vPIC VIN decoder · Incentives: OpenAI web search.</p>
</main><script>{JS}</script></body></html>"""


def email_subject(ctx):
    results = ctx["results"]
    new = 0 if ctx["first_run"] else sum(1 for r in results if r["is_new"])
    drops = sum(1 for r in results if r["price_drop"])
    best = best_verified(results)
    head = f"CarFinder: {new} new, {drops} price cut{'s' if drops != 1 else ''}"
    if best:
        head += f" — top: {best['year']} {best['model']} {display_trim(best)} {money(best['price'])}"
    return head


def render_email(ctx):
    results = ctx["results"]
    font = "font-family:-apple-system,'Segoe UI',Roboto,Arial,sans-serif"
    td = f"padding:10px 8px;border-bottom:1px solid #e4e7ec;vertical-align:top;{font}"

    def rows(items):
        out = []
        for r in items:
            tags = []
            if r["is_new"] and not ctx["first_run"]:
                tags.append("NEW")
            if r["price_drop"]:
                tags.append(f"▼{money(r['price_drop'])}")
            if r["is_hybrid"] is None or r["is_awd"] is None:
                tags.append("verify hybrid/AWD")
            pct = ""
            if r["pct_below"] is not None:
                color = "#137333" if r["pct_below"] > 0 else "#c5221f"
                pct = (f'<span style="color:{color};font-weight:600">{abs(r["pct_below"]):.1f}% '
                       f'{"below" if r["pct_below"] > 0 else "above"} market</span>')
            miles = "" if r["condition"] == "new" or r["miles"] is None else f" · {r['miles']:,} mi"
            dist = f" · {r['distance']:,} mi away" if r["distance"] is not None else ""
            out.append(
                f'<tr><td style="{td}"><div style="font-size:12px;color:#5f6b7a;text-transform:uppercase">'
                f'{r["year"]} {e(r["make"])} {e(r["model"])} · {e(COND_LABEL[r["condition"]])}{e(miles)}</div>'
                f'<div style="font-size:18px;font-weight:700">{link(r["url"], display_trim(r))} '
                f'<span style="font-size:12px;color:#137333">{e(" ".join(tags))}</span></div>'
                f'<div style="font-size:13px;color:#5f6b7a">{e(r["dealer"])}, {e(r["city"])} {e(r["state"])}{e(dist)}</div></td>'
                f'<td style="{td};text-align:right;white-space:nowrap"><div style="font-size:20px;font-weight:800">'
                f'{money(r["price"])}</div><div style="font-size:13px">{pct}</div></td></tr>')
        return f'<table style="border-collapse:collapse;width:100%;max-width:640px">{"".join(out)}</table>'

    h3 = f"margin:22px 0 6px;font-size:17px;{font}"
    changes = [r for r in results if r["price_drop"] or (r["is_new"] and not ctx["first_run"])]
    parts = [f'<p style="{font};font-size:14px">{len(results)} matching listings today. '
             f'Full report attached (open it in a browser).</p>']
    if changes:
        parts.append(f'<h3 style="{h3}">New listings &amp; price cuts</h3>' + rows(changes[:15]))
    for label, top in top_by_search(results, ctx["cfg"], 10):
        parts.append(f'<h3 style="{h3}">Top deals: {e(label)}</h3>' + rows(top))
    scout = ctx["scout"]
    if scout and scout["fresh"] and not scout["data"].get("error"):
        inc = [x for x in scout["data"].get("incentives") or [] if isinstance(x, dict)]
        if inc:
            lis = "".join(
                f'<li style="margin:4px 0"><b>{e(x.get("model"))} {e(x.get("years"))}</b>: {e(x.get("summary"))} '
                f'<b>{e(x.get("amount") or "")}</b>{(" (expires " + e(x["expires"]) + ")") if x.get("expires") else ""} '
                f'{link(x.get("source_url"), "source") if x.get("source_url") else ""}</li>' for x in inc)
            parts.append(f'<h3 style="{h3}">Incentives (AI scout)</h3><ul style="{font};font-size:14px">{lis}</ul>')
    return "<html><body>" + "".join(parts) + "</body></html>"
