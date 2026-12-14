"""Pages 5-6: compare this week against the previous week (alarm history + OEE Dive Deep)."""
import collections
import csv
import datetime as dt
import html
import statistics

esc = html.escape
GOOD, BAD, FLAT = "#2e7d32", "#c62828", "#5f6b7a"


def hm(sec):
    sec = round(sec)
    return f"{sec // 3600} h {(sec % 3600) // 60:02d} m" if sec >= 3600 else f"{sec // 60} m {sec % 60:02d} s"


def load_alarms(path):
    rows = [x for x in csv.DictReader(open(path)) if x["Event Time"] and x["Area"].startswith("CP-2")]
    for x in rows:
        h, m, s = map(int, x["Duration"].split(":"))
        x["s"] = h * 3600 + m * 60 + s
        x["t"] = dt.datetime.fromisoformat(x["Event Time"])
    return rows


def load_dive(path, week):
    lines = list(csv.reader(open(path, newline="", encoding="utf-8-sig", errors="ignore"),
                            delimiter="\t" if "\t" in open(path, encoding="utf-8-sig", errors="ignore").read(2000) else ","))
    i = next(k for k, r in enumerate(lines) if "MHE ID" in r)
    hdr = lines[i]
    mp = collections.OrderedDict()
    for r in lines[i + 1:]:
        if len(r) < len(hdr) or not any(r):
            continue
        d = dict(zip(hdr, r))
        if d["Week"] != str(week):
            continue
        m = mp.setdefault(d["MHE ID"], {"desc": d["Description"], "st": collections.Counter(), "rt": 0.0})
        m["st"][d["Status"]] += float(d["PPT"] or 0)
        m["rt"] += float(d["Run Time"] or 0)
    for m in mp.values():
        m["ppt"] = sum(m["st"].values())
        m["down"] = m["ppt"] - m["rt"]
        m["A"] = m["rt"] / m["ppt"] if m["ppt"] else 0
    return dict(sorted(mp.items()))


def alarm_metrics(rows):
    def sel(pred):
        sub = [x for x in rows if pred(x["Description"])]
        return len(sub), sum(x["s"] for x in sub)
    pulls = sel(lambda d: "PULLCORD PULLED" in d)
    out = collections.OrderedDict()
    out["Total CP-2 alarms"] = (len(rows), None)
    out["Alarms per day"] = (len(rows) / max(1, len({x["t"].date() for x in rows})), None)
    out["E-stop pulls (all cords)"] = pulls
    out["PC02315-1 pulls"] = sel(lambda d: "PC02315-1 EMERGENCY STOP PULLCORD" in d)
    out["Other pullcords"] = (pulls[0] - out["PC02315-1 pulls"][0], pulls[1] - out["PC02315-1 pulls"][1])
    out["E-stop awaiting reset"] = sel(lambda d: "AWAITING RESET" in d)
    out["Jams (all photo-eyes)"] = sel(lambda d: d.startswith("JAM"))
    out["PE02300-4 jams"] = sel(lambda d: "(PE02300-4)" in d)
    out["PE02300-3 jams"] = sel(lambda d: "(PE02300-3)" in d)
    out["PE02310-1 jams"] = sel(lambda d: "(PE02310-1)" in d)
    out["Shipping full warnings"] = sel(lambda d: "SHIPPING IS" in d and "FULL" in d)
    out["VFD drop-outs (comm link down)"] = sel(lambda d: d.startswith("COMM ERROR"))
    out["Median alarm duration (s)"] = (statistics.median(x["s"] for x in rows), None)
    return out


def arrow(prev, cur, lower_is_better=True):
    if prev == cur:
        return f'<span style="color:{FLAT}">– 0%</span>'
    if prev == 0:
        return f'<span style="color:{BAD if lower_is_better else GOOD}">▲ new</span>'
    pct = (cur - prev) / prev
    up = cur > prev
    col = (BAD if up else GOOD) if lower_is_better else (GOOD if up else BAD)
    return f'<span style="color:{col};font-weight:600">{"▲" if up else "▼"} {abs(pct):.0%}</span>'


def paired_bars(items, prev_lbl, cur_lbl, valfmt, w=480, label_w=150):
    """items: [(label, prev, cur)] -> SVG with two bars per label."""
    bh, gap = 9, 9
    vmax = max([max(p, c) for _, p, c in items] + [1])
    pw = w - label_w - 70
    h = len(items) * (2 * bh + gap) + 4
    out = [f'<svg viewBox="0 0 {w} {h}" class="chart">']
    for i, (lab, p, c) in enumerate(items):
        y = i * (2 * bh + gap) + 2
        out.append(f'<text x="{label_w-6}" y="{y+bh+3}" text-anchor="end" class="lbl">{esc(lab)}</text>')
        for j, (v, col, nm) in enumerate(((p, "#9fb3c8", prev_lbl), (c, "#2b6cb0", cur_lbl))):
            bw = max(1, v / vmax * pw)
            yy = y + j * bh
            out.append(f'<rect x="{label_w}" y="{yy}" width="{bw:.1f}" height="{bh-1}" fill="{col}"><title>{esc(lab)} {nm}: {valfmt(v)}</title></rect>')
            out.append(f'<text x="{label_w+bw+4:.1f}" y="{yy+bh-2}" class="val">{valfmt(v)}</text>')
    out.append("</svg>")
    return "".join(out)


def build_compare(prev_alarm_csv, prev_dive_csv, cur_rows, cur_dive_csv, wk, prev_wk=None):
    pw_ = int(prev_wk) if prev_wk else int(wk) - 1
    P, C = f"Wk {pw_}", f"Wk {wk}"
    prev_rows = load_alarms(prev_alarm_csv)
    am_p, am_c = alarm_metrics(prev_rows), alarm_metrics(cur_rows)
    span = lambda r: f"{min(x['t'] for x in r):%a %b %d %H:%M} – {max(x['t'] for x in r):%a %b %d %H:%M}"

    trs = []
    for k in am_c:
        (pn, ps), (cn, cs) = am_p[k], am_c[k]
        fmtn = (lambda v: f"{v:,.0f}")
        cnt = f'<td class="r">{fmtn(pn)}</td><td class="r">{fmtn(cn)}</td><td class="r">{arrow(pn, cn)}</td>'
        tm = (f'<td class="r">{hm(ps)}</td><td class="r">{hm(cs)}</td><td class="r">{arrow(ps, cs)}</td>'
              if ps is not None else '<td></td><td></td><td></td>')
        trs.append(f"<tr><td>{esc(k)}</td>{cnt}{tm}</tr>")

    # pullcord and jam detail charts
    def per(rows, key):
        n, s = collections.Counter(), collections.Counter()
        for x in rows:
            if key(x["Description"]):
                lab = x["Description"].split("(")[-1].rstrip(")") if x["Description"].startswith("JAM") else x["Description"].split(" ")[2]
                n[lab] += 1
                s[lab] += x["s"]
        return n, s
    pn_, ps_ = per(prev_rows, lambda d: "PULLCORD PULLED" in d)
    cn_, cs_ = per(cur_rows, lambda d: "PULLCORD PULLED" in d)
    cords = sorted(set(pn_) | set(cn_), key=lambda k: -(pn_[k] + cn_[k]))[:8]
    jpn, jps = per(prev_rows, lambda d: d.startswith("JAM"))
    jcn, jcs = per(cur_rows, lambda d: d.startswith("JAM"))
    eyes = sorted(set(jpn) | set(jcn), key=lambda k: -(jps[k] + jcs[k]))[:8]
    legend = (f'<div class="keys"><span><span class="sw" style="background:#9fb3c8"></span>{P}</span>'
              f'<span><span class="sw" style="background:#2b6cb0"></span>{C}</span></div>')
    num = lambda v: f"{v:,.0f}"
    tim = lambda v: hm(v)

    p5 = f"""
<section class="page">
  <h1 style="font-size:20px">Week {wk} vs week {pw_}: alarms</h1>
  <div class="sub">Page 5 of 6: CP-2 alarm history, this week against last week. ▲ = went up, ▼ = went down. Green = better, red = worse.
  Exports: {P} {span(prev_rows)}, {C} {span(cur_rows)}.</div>
  <div class="card"><table class="leg">
    <tr><th>Metric</th><th class="r">{P} count</th><th class="r">{C} count</th><th class="r">Change</th><th class="r">{P} time</th><th class="r">{C} time</th><th class="r">Change</th></tr>
    {''.join(trs)}</table></div>
  <div class="row">
    <div class="card"><h2>E-stop pulls by pullcord (count)</h2>{legend}{paired_bars([(k, pn_[k], cn_[k]) for k in cords], P, C, num)}</div>
    <div class="card"><h2>E-stop pulled time by pullcord</h2>{legend}{paired_bars([(k, ps_[k], cs_[k]) for k in cords], P, C, tim)}</div>
  </div>
  <div class="row">
    <div class="card"><h2>Jams by photo-eye (count)</h2>{legend}{paired_bars([(k, jpn[k], jcn[k]) for k in eyes], P, C, num)}</div>
    <div class="card"><h2>Jam time by photo-eye</h2>{legend}{paired_bars([(k, jps[k], jcs[k]) for k in eyes], P, C, tim)}</div>
  </div>
</section>"""

    # OEE comparison
    dp, dc = load_dive(prev_dive_csv, pw_), load_dive(cur_dive_csv, wk)
    causes = ["Estop activated", "Jam detected", "Motor drive fault", "Ethernet/IP fault", "Faulted"]
    tot = lambda d, c: sum(m["st"][c] for m in d.values())
    crow = []
    for c in causes + ["__total"]:
        a = sum(m["down"] for m in dp.values()) if c == "__total" else tot(dp, c)
        b = sum(m["down"] for m in dc.values()) if c == "__total" else tot(dc, c)
        if not a and not b:
            continue
        name = "<b>Total downtime</b>" if c == "__total" else esc(c)
        crow.append(f'<tr><td>{name}</td><td class="r">{hm(a)}</td><td class="r">{hm(b)}</td><td class="r">{"+" if b>=a else "−"}{hm(abs(b-a))}</td><td class="r">{arrow(a, b)}</td></tr>')
    mrow = []
    for k in dc:
        a, b = dp.get(k), dc[k]
        pa = a["A"] if a else 0
        d = (b["A"] - pa) * 100
        col = GOOD if d > 0.005 else BAD if d < -0.005 else FLAT
        mrow.append(f'<tr><td><b>{k}</b> {esc(b["desc"])}</td><td class="r">{pa:.2%}</td><td class="r">{b["A"]:.2%}</td>'
                    f'<td class="r" style="color:{col};font-weight:600">{"▲" if d>0.005 else "▼" if d<-0.005 else "–"} {abs(d):.2f} pts</td>'
                    f'<td class="r">{hm(a["down"]) if a else "–"}</td><td class="r">{hm(b["down"])}</td><td class="r">{arrow(a["down"] if a else 0, b["down"])}</td>'
                    f'<td class="r">{hm(a["st"]["Estop activated"]) if a else "–"}</td><td class="r">{hm(b["st"]["Estop activated"])}</td>'
                    f'<td class="r">{hm(a["st"]["Jam detected"]) if a else "–"}</td><td class="r">{hm(b["st"]["Jam detected"])}</td></tr>')
    a_items = [(f"{k} {dc[k]['desc']}", dp[k]["A"] * 100 if k in dp else 0, dc[k]["A"] * 100) for k in dc]
    lo = min(min(p, c) for _, p, c in a_items)
    base = max(0, int(lo) - 2)
    a_chart = paired_bars([(l, p - base, c - base) for l, p, c in a_items], P, C, lambda v: f"{v+base:.2f}%", w=480, label_w=170)
    d_chart = paired_bars([(f"{k} {dc[k]['desc']}", dp[k]["down"] if k in dp else 0, dc[k]["down"]) for k in dc], P, C, tim, w=480, label_w=170)

    worst = min(dc, key=lambda k: dc[k]["A"] - (dp[k]["A"] if k in dp else 0))
    best = max(dc, key=lambda k: dc[k]["A"] - (dp[k]["A"] if k in dp else 0))
    tp, tc = sum(m["down"] for m in dp.values()), sum(m["down"] for m in dc.values())
    jp_, jc_ = tot(dp, "Jam detected"), tot(dc, "Jam detected")
    ep_, ec_ = tot(dp, "Estop activated"), tot(dc, "Estop activated")
    p6 = f"""
<section class="page">
  <h1 style="font-size:20px">Week {wk} vs week {pw_}: OEE availability and downtime</h1>
  <div class="sub">Page 6 of 6: from the OEE Dive Deep exports. Downtime is summed per MP, the same way the dashboard counts it. A change is in percentage points (pts).</div>
  <div class="row">
    <div class="card"><h2>Downtime by cause, all CP-2 MPs</h2><table class="leg">
      <tr><th>Cause</th><th class="r">{P}</th><th class="r">{C}</th><th class="r">Difference</th><th class="r">Change</th></tr>{''.join(crow)}</table></div>
    <div class="card"><h2>Summary</h2><ul class="find">
      <li><b>Total downtime {"rose" if tc > tp else "fell"} from {hm(tp)} to {hm(tc)}</b> ({arrow(tp, tc)}).</li>
      <li><b>Jams:</b> {hm(jp_)} → {hm(jc_)} ({arrow(jp_, jc_)}). <b>E-stops:</b> {hm(ep_)} → {hm(ec_)} ({arrow(ep_, ec_)}).</li>
      <li><b>Biggest drop in availability:</b> {worst} {esc(dc[worst]["desc"])}, {dp[worst]["A"]:.2%} → {dc[worst]["A"]:.2%}.</li>
      <li><b>Biggest gain:</b> {best} {esc(dc[best]["desc"])}, {dp[best]["A"]:.2%} → {dc[best]["A"]:.2%}.</li>
      <li>PC02315-1 pulls: {am_p["PC02315-1 pulls"][0]} → {am_c["PC02315-1 pulls"][0]} ({arrow(am_p["PC02315-1 pulls"][0], am_c["PC02315-1 pulls"][0])}). PE02300-4 jams: {am_p["PE02300-4 jams"][0]} → {am_c["PE02300-4 jams"][0]} ({arrow(am_p["PE02300-4 jams"][0], am_c["PE02300-4 jams"][0])}).</li></ul></div>
  </div>
  <div class="row">
    <div class="card"><h2>Availability by MP (axis starts at {base}%)</h2>{legend}{a_chart}</div>
    <div class="card"><h2>Downtime by MP</h2>{legend}{d_chart}</div>
  </div>
  <div class="card"><h2>Per-MP detail</h2><table class="leg">
    <tr><th>MP</th><th class="r">A {P}</th><th class="r">A {C}</th><th class="r">A change</th><th class="r">Down {P}</th><th class="r">Down {C}</th><th class="r">Change</th>
    <th class="r">E-stop {P}</th><th class="r">E-stop {C}</th><th class="r">Jam {P}</th><th class="r">Jam {C}</th></tr>{''.join(mrow)}</table></div>
</section>"""
    return p5 + p6
