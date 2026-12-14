"""CP-2 weekly alarm + OEE report builder.

Reads an Ignition AlarmHistory export and an OEE "Dive Deep" export (.xlsx or .csv),
optionally the same two files for a previous week, and writes one self-contained
HTML report (inline SVG charts, no internet needed).
"""
import collections
import csv
import datetime as dt
import html
import os
import tempfile

from compare_pages import build_compare
from extra_pages import build_extra


# ---------------------------------------------------------------- file loading
def _cell(v):
    """Turn an Excel cell value into the text form the report expects."""
    if v is None:
        return ""
    if isinstance(v, dt.datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, dt.time):
        return v.strftime("%H:%M:%S")
    if isinstance(v, dt.timedelta):
        s = int(v.total_seconds())
        return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _read_table(path):
    """Return all rows of the first sheet (xlsx) or the file (csv / tab-separated) as lists of strings."""
    if path.lower().endswith((".xlsx", ".xlsm")):
        import warnings
        import openpyxl
        warnings.filterwarnings("ignore", module="openpyxl")
        # Not read_only: these Ignition exports have a wrong sheet-size header, and read-only mode would see only row 1.
        ws = openpyxl.load_workbook(path, data_only=True).worksheets[0]
        return [[_cell(v) for v in r] for r in ws.iter_rows(values_only=True)]
    with open(path, newline="", encoding="utf-8-sig", errors="ignore") as f:
        sample = f.read(4000)
        f.seek(0)
        return list(csv.reader(f, delimiter="\t" if "\t" in sample else ","))


def _to_csv(path, must_have, tmpdir, name):
    """Find the header row containing `must_have`, drop title rows above it, save as a clean CSV."""
    rows = _read_table(path)
    try:
        i = next(k for k, r in enumerate(rows) if must_have in [c.strip() for c in r])
    except StopIteration:
        raise ValueError(f"{os.path.basename(path)}: no '{must_have}' column found. Is this the right file?") from None
    hdr = [c.strip() for c in rows[i]]
    out = os.path.join(tmpdir, name)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(hdr)
        for r in rows[i + 1:]:
            if any(c.strip() for c in r):
                w.writerow((r + [""] * len(hdr))[:len(hdr)])
    return out


def dive_week(dive_csv, before=None):
    """Week number in a Dive Deep export.

    Returns the latest week in the file, or with `before`, the latest week earlier than it
    (so a multi-week export can be used as "last week").
    """
    weeks = {int(r["Week"]) for r in csv.DictReader(open(dive_csv, encoding="utf-8")) if r.get("Week", "").strip().isdigit()}
    if before is not None:
        weeks = {w for w in weeks if w < before} or weeks
    if not weeks:
        raise ValueError("The Dive Deep file has no Week values.")
    return max(weeks)


def build_report(alarm_path, dive_path, prev_alarm_path=None, prev_dive_path=None, out_path=None, log=print):
    """Build the report. Returns the path of the HTML file written.

    The output goes next to the current week's alarm file unless out_path is given.
    """
    with tempfile.TemporaryDirectory() as tmp:
        log("Reading this week's alarm export...")
        a = _to_csv(alarm_path, "Event Time", tmp, "alarms.csv")
        log("Reading this week's Dive Deep export...")
        d = _to_csv(dive_path, "MHE ID", tmp, "dive.csv")
        wk = dive_week(d)
        pa = pd = pwk = None
        if prev_alarm_path and prev_dive_path:
            log("Reading last week's files...")
            pa = _to_csv(prev_alarm_path, "Event Time", tmp, "prev_alarms.csv")
            pd = _to_csv(prev_dive_path, "MHE ID", tmp, "prev_dive.csv")
            pwk = dive_week(pd, before=wk)
            if pwk == wk:
                raise ValueError(f"Both Dive Deep files are for week {wk}. Pick last week's file for the comparison.")
        log(f"Building report for week {wk}" + (f" vs week {pwk}" if pwk else "") + "...")
        doc = _render(a, wk, d, pa, pd, pwk)
    if not out_path:
        out_path = os.path.join(os.path.dirname(os.path.abspath(alarm_path)), f"CP2_Report_Week{wk}.html")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(doc)
    log(f"Saved: {out_path}")
    return out_path


# ---------------------------------------------------------------- report body
def _render(SRC, WK, OEE_SRC, PREV_SRC=None, PREV_OEE=None, PREV_WK=None):
    """Build the full HTML report and return it as a string."""
    all_rows = [x for x in csv.DictReader(open(SRC, encoding="utf-8")) if x["Event Time"]]
    SITE_N = len(all_rows)
    rows = [x for x in all_rows if x["Area"].startswith("CP-2")]
    for x in rows:
        x["t"] = dt.datetime.fromisoformat(x["Event Time"])
        h, m, s = map(int, x["Duration"].split(":"))
        x["s"] = h * 3600 + m * 60 + s
        x["cat"] = x["Description"].split(" - ")[0]
        x["area"] = x["Area"] or "(blank)"

    N = len(rows)
    t0 = min(x["t"] for x in rows)
    t1 = max(x["t"] for x in rows)
    ndays = (t1.date() - t0.date()).days + 1
    total_h = sum(x["s"] for x in rows) / 3600
    durs = sorted(x["s"] for x in rows)
    median_s = durs[N // 2]

    COL = {"JAM": "#d9534f", "WARNING": "#f0ad4e", "FAULT": "#6f42c1",
           "COMM ERROR": "#0d6efd", "PLC WARNING": "#20a39e"}
    CATS = ["JAM", "WARNING", "FAULT", "COMM ERROR", "PLC WARNING"]
    esc = html.escape


    def fmt(n):
        return f"{n:,.0f}"


    # ---------- chart helpers (pure SVG, no external libraries) ----------
    def hbar(items, unit="", color="#2b6cb0", w=520, label_w=250, bar_h=18, gap=5, valfmt=fmt, maxlab=42):
        """items: list of (label, value) or (label, value, color)."""
        h = len(items) * (bar_h + gap) + 4
        vmax = max(i[1] for i in items) or 1
        plot_w = w - label_w - 60
        out = [f'<svg viewBox="0 0 {w} {h}" role="img" class="chart">']
        for k, it in enumerate(items):
            lab, v = it[0], it[1]
            c = it[2] if len(it) > 2 else color
            y = k * (bar_h + gap) + 2
            bw = max(1, v / vmax * plot_w)
            short = lab if len(lab) <= maxlab else lab[:maxlab - 3] + "…"
            out.append(f'<text x="{label_w-6}" y="{y+bar_h*0.72}" text-anchor="end" class="lbl"><title>{esc(lab)}</title>{esc(short)}</text>')
            out.append(f'<rect x="{label_w}" y="{y}" width="{bw:.1f}" height="{bar_h}" rx="2" fill="{c}"><title>{esc(lab)}: {valfmt(v)}{unit}</title></rect>')
            out.append(f'<text x="{label_w+bw+5:.1f}" y="{y+bar_h*0.72}" class="val">{valfmt(v)}{unit}</text>')
        out.append("</svg>")
        return "".join(out)


    def stacked_weekly(w=1000, h=260):
        wk = collections.defaultdict(lambda: collections.Counter())
        for x in rows:
            wk[x["t"].date()][x["cat"]] += 1
        weeks = sorted(wk)
        ml, mr, mt, mb = 45, 10, 10, 42
        pw, ph = w - ml - mr, h - mt - mb
        vmax = max(sum(c.values()) for c in wk.values())
        step = 200 if vmax > 600 else (50 if vmax > 150 else 25)
        top = ((vmax // step) + 1) * step
        bw = pw / len(weeks)
        out = [f'<svg viewBox="0 0 {w} {h}" role="img" class="chart">']
        for g in range(0, top + 1, step):
            y = mt + ph - g / top * ph
            out.append(f'<line x1="{ml}" x2="{w-mr}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>')
            out.append(f'<text x="{ml-6}" y="{y+4:.1f}" text-anchor="end" class="axis">{g:,}</text>')
        for i, d in enumerate(weeks):
            x0 = ml + i * bw + bw * 0.12
            y = mt + ph
            tot = sum(wk[d].values())
            for c in CATS:
                v = wk[d][c]
                if not v:
                    continue
                bh = v / top * ph
                y -= bh
                out.append(f'<rect x="{x0:.1f}" y="{y:.1f}" width="{bw*0.76:.1f}" height="{bh:.1f}" fill="{COL[c]}"><title>Week of {d:%b %d}: {c} {v:,}</title></rect>')
            partial = d == t0.date() and t0.hour > 6
            out.append(f'<text x="{x0+bw*0.38:.1f}" y="{y-4:.1f}" text-anchor="middle" class="val">{tot:,}</text>')
            out.append(f'<text x="{x0+bw*0.38:.1f}" y="{mt+ph+15}" text-anchor="middle" class="axis">{d:%a %b %d}{"*" if partial else ""}</text>')
        out.append(f'<text x="{ml+pw/2}" y="{h-4}" text-anchor="middle" class="axis">Day · * partial day (export starts mid-day)</text>')
        out.append("</svg>")
        return "".join(out)


    def donut(counts, size=220):
        tot = sum(counts.values())
        cx = cy = size / 2
        r, rw = size / 2 - 8, 34
        import math
        out = [f'<svg viewBox="0 0 {size} {size}" role="img" class="chart donut">']
        a0 = -math.pi / 2
        for c in CATS:
            v = counts.get(c, 0)
            if not v:
                continue
            a1 = a0 + v / tot * 2 * math.pi
            large = 1 if a1 - a0 > math.pi else 0
            p = lambda a, rr: (cx + rr * math.cos(a), cy + rr * math.sin(a))
            (x1, y1), (x2, y2) = p(a0, r), p(a1, r)
            (x3, y3), (x4, y4) = p(a1, r - rw), p(a0, r - rw)
            out.append(f'<path d="M{x1:.2f},{y1:.2f} A{r},{r} 0 {large} 1 {x2:.2f},{y2:.2f} L{x3:.2f},{y3:.2f} A{r-rw},{r-rw} 0 {large} 0 {x4:.2f},{y4:.2f} Z" fill="{COL[c]}"><title>{c}: {v:,} ({v/tot:.0%})</title></path>')
            a0 = a1
        out.append(f'<text x="{cx}" y="{cy-2}" text-anchor="middle" class="big">{tot:,}</text>')
        out.append(f'<text x="{cx}" y="{cy+16}" text-anchor="middle" class="axis">alarms</text></svg>')
        return "".join(out)


    def legend(counts, hours):
        tot = sum(counts.values())
        li = []
        for c in CATS:
            li.append(f'<tr><td><span class="sw" style="background:{COL[c]}"></span>{c}</td>'
                      f'<td class="r">{counts[c]:,}</td><td class="r">{counts[c]/tot:.0%}</td><td class="r">{hours[c]:,.0f} h</td></tr>')
        return ('<table class="leg"><tr><th>Type</th><th class="r">Count</th><th class="r">Share</th><th class="r">Active time</th></tr>'
                + "".join(li) + "</table>")


    def heatmap(w=1000, h=230):
        grid = collections.Counter((x["t"].weekday(), x["t"].hour) for x in rows)
        vmax = max(grid.values())
        days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        ml, mt = 40, 8
        cw = (w - ml - 10) / 24
        ch = (h - mt - 28) / 7
        out = [f'<svg viewBox="0 0 {w} {h}" role="img" class="chart">']
        for d in range(7):
            out.append(f'<text x="{ml-6}" y="{mt+d*ch+ch*0.65:.1f}" text-anchor="end" class="axis">{days[d]}</text>')
            for hr in range(24):
                v = grid[(d, hr)]
                a = v / vmax
                # white -> deep red
                r_, g_, b_ = int(255 - a * (255 - 178)), int(255 - a * (255 - 34)), int(255 - a * (255 - 34))
                out.append(f'<rect x="{ml+hr*cw:.1f}" y="{mt+d*ch:.1f}" width="{cw-1.5:.1f}" height="{ch-1.5:.1f}" rx="2" fill="rgb({r_},{g_},{b_})"><title>{days[d]} {hr:02d}:00 – {v} alarms</title></rect>')
                if a > 0.55:
                    out.append(f'<text x="{ml+hr*cw+cw/2:.1f}" y="{mt+d*ch+ch*0.65:.1f}" text-anchor="middle" class="hm">{v}</text>')
        for hr in range(0, 24, 2):
            out.append(f'<text x="{ml+hr*cw+cw/2:.1f}" y="{mt+7*ch+14:.1f}" text-anchor="middle" class="axis">{hr:02d}:00</text>')
        out.append("</svg>")
        return "".join(out)


    def vbars(items, w=480, h=220, color="#2b6cb0"):
        ml, mb, mt = 10, 34, 18
        pw, ph = w - 2 * ml, h - mb - mt
        vmax = max(v for _, v in items)
        bw = pw / len(items)
        out = [f'<svg viewBox="0 0 {w} {h}" role="img" class="chart">']
        for i, (lab, v) in enumerate(items):
            bh = v / vmax * ph
            x0 = ml + i * bw + bw * 0.12
            out.append(f'<rect x="{x0:.1f}" y="{mt+ph-bh:.1f}" width="{bw*0.76:.1f}" height="{bh:.1f}" rx="2" fill="{color}"><title>{lab}: {v:,}</title></rect>')
            out.append(f'<text x="{x0+bw*0.38:.1f}" y="{mt+ph-bh-4:.1f}" text-anchor="middle" class="val">{v:,}</text>')
            out.append(f'<text x="{x0+bw*0.38:.1f}" y="{mt+ph+15}" text-anchor="middle" class="axis">{lab}</text>')
        out.append(f'<line x1="{ml}" x2="{w-ml}" y1="{mt+ph}" y2="{mt+ph}" class="grid"/></svg>')
        return "".join(out)


    # ---------- aggregates ----------
    cat_n = collections.Counter(x["cat"] for x in rows)
    cat_h = collections.defaultdict(float)
    area_n = collections.Counter(x["area"] for x in rows)
    area_h = collections.defaultdict(float)
    desc_n = collections.Counter(x["Description"] for x in rows)
    desc_h = collections.defaultdict(float)
    desc_cat = {}
    for x in rows:
        cat_h[x["cat"]] += x["s"] / 3600
        area_h[x["area"]] += x["s"] / 3600
        desc_h[x["Description"]] += x["s"] / 3600
        desc_cat[x["Description"]] = x["cat"]

    areas_by_n = [(a, v) for a, v in area_n.most_common() if a != "(blank)"]
    areas_by_h = sorted(((a, v) for a, v in area_h.items() if a != "(blank)"), key=lambda kv: -kv[1])

    top_n = [(d, v, COL[desc_cat[d]]) for d, v in desc_n.most_common(10)]
    top_h = [(d, v, COL[desc_cat[d]]) for d, v in sorted(desc_h.items(), key=lambda kv: -kv[1])[:10]]

    buckets = [("<10s", 0, 10), ("10–30s", 10, 30), ("30s–1m", 30, 60), ("1–5m", 60, 300),
               ("5–15m", 300, 900), ("15–60m", 900, 3600), ("1–4h", 3600, 14400), (">4h", 14400, 10**9)]
    dist = [(b, sum(1 for s in durs if lo <= s < hi)) for b, lo, hi in buckets]

    # headline numbers used in findings
    estop = desc_n["WARNING - PC02315-1 EMERGENCY STOP PULLCORD PULLED"]
    reset = desc_n["WARNING - EMERGENCY STOP AWAITING RESET"]
    pe4 = desc_n["JAM - TAKEAWAY (PE02300-4)"]
    decant_h = sum(v for d, v in desc_h.items() if "DECANT" in d)
    decant_oct_h = sum(x["s"] for x in rows if "DECANT" in x["Description"] and x["t"].month == 10) / 3600
    over4h = sum(1 for s in durs if s >= 14400)
    grid = collections.Counter(x["t"].hour for x in rows)
    h2_5 = sum(grid[h] for h in (2, 3, 4, 5))
    busiest_day, busiest_n = collections.Counter(x["t"].date() for x in rows).most_common(1)[0]
    long_n = sum(1 for x in rows if x['s'] >= 3600)
    long_cp1 = sum(1 for x in rows if x['s'] >= 3600 and x['area'].startswith('CP-1'))
    tk_j = sum(1 for x in rows if x["cat"] == "JAM" and x["area"] == "CP-2 - TAKEAWAY")
    all_j = cat_n["JAM"]
    pe4_oct = sum(1 for x in rows if x["Description"] == "JAM - TAKEAWAY (PE02300-4)" and x["t"].month == 10)
    pe4_nov = sum(1 for x in rows if x["Description"] == "JAM - TAKEAWAY (PE02300-4)" and x["t"].month == 11)
    F50 = "WARNING - SHIPPING IS 50% FULL (PE02325-2)"
    full50_h, full50_n = desc_h[F50], desc_n[F50]
    _lg = sorted((x for x in rows if x["Description"] == F50), key=lambda x: -x["s"])[:2]
    long1 = " and ".join(f"{x['s']/3600:.1f} h on {x['t']:%b %d}" for x in _lg)

    outages = sorted((x for x in rows if x["cat"] == "COMM ERROR"), key=lambda x: x["t"])
    outage_txt = "; ".join(f"{x['Description'].split(' - ')[1].split(' ')[0]} {x['t']:%a %H:%M} for {x['s']//60} m {x['s']%60:02d} s" for x in outages)
    _f = max(rows, key=lambda x: x["s"])
    full100_name = _f["Description"]
    full100_long, full100_day = f"{_f['s']//3600} h {(_f['s']%3600)//60} m", f"{_f['t']:%a %b %d %H:%M}"
    cp2 = sum(v for a, v in area_n.items() if a.startswith("CP-2"))

    kpis = [
        (fmt(N), "alarm events"),
        (f"{ndays}", f"days ({t0:%b %d} – {t1:%b %d, %Y})"),
        (f"{N/ndays:,.0f}", "alarms per day (avg)"),
        (f"{median_s} s", "median alarm duration"),
        (f"{total_h:,.0f} h", "total alarm-active time*"),
    ]
    kpi_html = "".join(f'<div class="kpi"><div class="kv">{v}</div><div class="kl">{esc(l)}</div></div>' for v, l in kpis)

    doc = f"""<!DOCTYPE html>
    <html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>CP-2 Alarm Report Week {WK} · {t0:%b %d} – {t1:%b %d, %Y}</title>
    <style>
    :root{{--ink:#1f2933;--mute:#5f6b7a;--line:#e3e7ec;--bg:#f4f6f8}}
    *{{box-sizing:border-box}}
    body{{margin:0;font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:var(--ink);background:var(--bg);line-height:1.4}}
    .page{{background:#fff;max-width:1100px;margin:18px auto;padding:28px 34px;box-shadow:0 1px 4px rgba(0,0,0,.08);border-radius:6px}}
    h1{{font-size:24px;margin:0 0 2px}} h2{{font-size:15px;margin:0 0 6px;color:#243b53}}
    .sub{{color:var(--mute);font-size:13px;margin-bottom:14px}}
    .kpis{{display:grid;grid-template-columns:repeat(5,1fr);gap:10px;margin-bottom:14px}}
    .kpi{{background:var(--bg);border-radius:6px;padding:10px 12px}}
    .kv{{font-size:22px;font-weight:700}} .kl{{font-size:12px;color:var(--mute)}}
    .card{{border:1px solid var(--line);border-radius:6px;padding:12px 14px;margin-bottom:12px}}
    .row{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}
    .row3{{display:grid;grid-template-columns:240px 1fr;gap:16px;align-items:center}}
    .note{{font-size:11.5px;color:var(--mute);margin-top:4px}}
    svg.chart{{width:100%;height:auto;display:block;font-size:11px}}
    svg.donut{{max-width:220px;margin:auto}}
    .lbl{{fill:var(--ink);font-size:11px}} .val{{fill:var(--mute);font-size:10.5px}}
    .axis{{fill:var(--mute);font-size:10.5px}} .grid{{stroke:var(--line);stroke-width:1}}
    .big{{font-size:24px;font-weight:700;fill:var(--ink)}} .hm{{fill:#fff;font-size:9.5px;font-weight:600}}
    .leg{{border-collapse:collapse;font-size:12.5px;width:100%}}
    .leg th,.leg td{{padding:4px 8px;border-bottom:1px solid var(--line);text-align:left}} .leg .r{{text-align:right}}
    .sw{{display:inline-block;width:11px;height:11px;border-radius:2px;margin-right:6px;vertical-align:-1px}}
    .keys{{display:flex;gap:14px;flex-wrap:wrap;font-size:11.5px;color:var(--mute);margin:2px 0 6px}}
    ul.find{{margin:4px 0 0;padding-left:18px;font-size:13px}} ul.find li{{margin-bottom:5px}}
    @media (max-width:760px){{
      .page{{padding:16px;margin:0;border-radius:0}}
      .kpis{{grid-template-columns:repeat(2,1fr)}} .row,.row3{{grid-template-columns:1fr}}
    }}
    @media print{{
      @page{{size:letter;margin:0.3in}}
      body{{background:#fff}} .page{{box-shadow:none;margin:0;padding:0;max-width:none;zoom:0.66;page-break-after:always;break-after:page}}
      .page:last-child{{page-break-after:auto;break-after:auto}} .card{{break-inside:avoid}}
    }}
    </style></head><body>

    <section class="page">
      <h1>CP-2 Alarm Report: Week {WK}</h1>
      <div class="sub">CP-2 areas only (Shipping, Takeaway, Packing Lane, Control Panel, SIOC) · {t0:%a %b %d, %Y %H:%M} to {t1:%a %b %d, %Y %H:%M} · Page 1 of 4: volume, trend and where alarms occur</div>
      <div class="kpis">{kpi_html}</div>

      <div class="card">
        <h2>Daily alarm volume by type</h2>
        <div class="keys">{''.join(f'<span><span class="sw" style="background:{COL[c]}"></span>{c}</span>' for c in CATS)}</div>
        {stacked_weekly()}
      </div>

      <div class="row">
        <div class="card"><h2>Alarm count by CP-2 area</h2>{hbar(areas_by_n, label_w=170, w=480, bar_h=14, gap=4)}</div>
        <div class="card"><h2>Alarm-active hours by CP-2 area</h2>{hbar(areas_by_h, unit=" h", label_w=170, w=480, bar_h=14, gap=4, color="#c05621")}</div>
      </div>

      <div class="card row3">
        <div>{donut(cat_n)}</div>
        <div><h2>Alarm types</h2>{legend(cat_n, cat_h)}
        <div class="note">*Active time is the sum of each alarm's duration. Alarms overlap (an E-stop pull also raises "awaiting reset"), so this overstates actual line downtime.</div></div>
      </div>
    </section>

    <section class="page">
      <h1 style="font-size:20px">CP-2 week {WK}: top alarms, timing and drive outages</h1>
      <div class="sub">Page 2 of 4: which alarms drive the volume and the hours, when they happen, and how long they last. Bar color = alarm type.</div>

      <div class="card"><h2>Top 10 alarms by count</h2>{hbar(top_n, label_w=380, w=1000, bar_h=15, gap=4, maxlab=70)}
        <div class="note">Active time for every alarm is on page 3.</div></div>

      <div class="card"><h2>When alarms happen: day of week × hour of day (all {N:,} CP-2 alarms)</h2>{heatmap()}</div>

      <div class="row">
        <div class="card"><h2>How long alarms last</h2>{vbars(dist, h=170)}
          <div class="note">{dist[0][1]+dist[1][1]:,} alarms ({(dist[0][1]+dist[1][1])/N:.0%}) clear within 30 seconds. {over4h} lasted over 4 hours.</div></div>
        <div class="card"><h2>Key findings</h2>
          <ul class="find">
            <li><b>E-stops are {(estop+reset)/N:.0%} of CP-2 alarms.</b> Pullcord PC02315-1 (Shipping) was pulled {estop:,} times ({desc_h["WARNING - PC02315-1 EMERGENCY STOP PULLCORD PULLED"]:.1f} h active), plus {reset:,} "E-stop awaiting reset" alarms. Zones 2G/2H are shared, so each pull also stops MPs 2042105, 2042260 and 2042320.</li>
            <li><b>Takeaway PE02300-4 is the top jam:</b> {pe4:,} jams, {desc_h["JAM - TAKEAWAY (PE02300-4)"]:.1f} h. With PE02300-3 ({desc_n["JAM - TAKEAWAY (PE02300-3)"]} jams, {desc_h["JAM - TAKEAWAY (PE02300-3)"]:.1f} h) it drives most of MP 2042320's jam downtime.</li>
            <li><b>{len(outages)} VFD drop-outs:</b> each drive faulted, then lost comms 3 s later. {outage_txt or "None this week"}. These show up as "Motor drive fault" + "Ethernet/IP fault" on the OEE dashboard.</li>
            <li><b>Longest single alarm:</b> {esc(full100_name)} stayed on for {full100_long} starting {full100_day}.</li>
            <li><b>02:00–05:59 is the busiest window:</b> {h2_5:,} alarms ({h2_5/N:.0%}). Busiest day: {busiest_day:%a %b %d} ({busiest_n} alarms). CP-2 is {N/SITE_N:.0%} of all site alarms this week.</li>
          </ul></div>
      </div>
      <div class="note">Source: AlarmHistory export, {N:+,} CP-2 events of {SITE_N:,} site events with timestamps. Times are as recorded in the export. Hover or tap bars for exact values.</div>
    </section>
    </body></html>"""


    g = dict(locals())
    g["OEE_SRC"], g["WEEK"] = OEE_SRC, str(WK)
    extra = build_extra(g)
    if PREV_SRC and PREV_OEE:
        extra += build_compare(PREV_SRC, PREV_OEE, rows, OEE_SRC, WK, PREV_WK)
        doc = doc.replace("of 4:", "of 6:")
        extra = extra.replace("of 4:", "of 6:")
    doc = doc.replace("</body></html>", extra + "</body></html>")
    return doc.replace(f"{N:+,}", f"{N:,}")


if __name__ == "__main__":
    import sys
    if len(sys.argv) not in (3, 5):
        sys.exit("usage: report_core.py ALARM DIVEDEEP [PREV_ALARM PREV_DIVEDEEP]")
    build_report(*sys.argv[1:])
