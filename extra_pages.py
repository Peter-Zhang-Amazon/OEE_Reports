"""Page 3 (every alarm by active time) and page 4 (OEE Dive Deep for the week)."""
import collections
import csv
import html

esc = html.escape
OEE_SRC = None
WEEK = ""

STATE_COL = {"Jam detected": "#d9534f", "Estop activated": "#f0ad4e", "Motor drive fault": "#6f42c1",
             "Ethernet/IP fault": "#0d6efd", "Faulted": "#20a39e", "Power line fault": "#8d6e63"}


def hm(h):
    s = round(h * 3600)
    if s >= 3600:
        return f"{s // 3600} h {(s % 3600) // 60:02d} m"
    return f"{s // 60} m {s % 60:02d} s"


def page3(g):
    items = sorted(g["desc_h"].items(), key=lambda kv: -kv[1])
    bars = [(f"{d}  ({g['desc_n'][d]}×)", v, g["COL"][g["desc_cat"][d]]) for d, v in items]
    total = sum(v for _, v in items)
    top3 = sum(v for _, v in items[:3])
    return f"""
<section class="page">
  <h1 style="font-size:20px">CP-2 week {WEEK}: every alarm by active time</h1>
  <div class="sub">Page 3 of 4: all {len(items)} CP-2 alarm types, ranked by total time active this week. (n×) = number of times it fired. Bar color = alarm type.</div>
  <div class="keys">{''.join(f'<span><span class="sw" style="background:{g["COL"][c]}"></span>{c}</span>' for c in g["CATS"])}</div>
  <div class="card">{g["hbar"](bars, w=1000, label_w=560, bar_h=13, gap=3, valfmt=hm, maxlab=88)}</div>
  <div class="note">Total {hm(total)} across all alarms; the top 3 account for {hm(top3)} ({top3/total:.0%}). Overlapping alarms are each counted in full
  (a VFD drop-out raises both a COMM ERROR and the PLC WARNING; an e-stop raises the pullcord alarm and then "awaiting reset"), so this total is higher than real downtime.</div>
</section>"""


def page4(g):
    if not OEE_SRC:
        return ""
    head = open(OEE_SRC, encoding="utf-8-sig", errors="ignore").read(300)
    rows = [r for r in csv.DictReader(open(OEE_SRC, newline="", encoding="utf-8-sig", errors="ignore"),
                                      delimiter="\t" if "\t" in head else ",") if r["Week"] == WEEK]
    mp = collections.OrderedDict()
    for r in sorted(rows, key=lambda r: r["MHE ID"]):
        m = mp.setdefault(r["MHE ID"], {"desc": r["Description"], "st": collections.Counter(), "rt": 0.0})
        m["st"][r["Status"]] += float(r["PPT"] or 0)
        m["rt"] += float(r["Run Time"] or 0)
    down_states = [s for s in STATE_COL if any(m["st"][s] for m in mp.values())]
    trs, chart = [], []
    for k, m in mp.items():
        st = m["st"]
        ppt = sum(st.values())
        down = ppt - m["rt"]
        m.update(ppt=ppt, down=down, A=m["rt"] / ppt if ppt else 0)
        cells = "".join(f'<td class="r" style="white-space:nowrap">{hm(st[s]/3600) if st[s] else "–"}</td>' for s in down_states)
        trs.append(f'<tr><td><b>{k}</b> {esc(m["desc"])}</td><td class="r">{st["Running"]/3600:.1f}</td><td class="r">{st["Stopped"]/3600:.1f}</td>'
                   f'<td class="r">{m["rt"]/3600:.1f}</td>{cells}<td class="r">{down/3600:.2f}</td><td class="r">{ppt/3600:.1f}</td>'
                   f'<td class="r"><b>{m["A"]:.2%}</b></td></tr>')
    # stacked downtime bars
    w, label_w, bh, gap = 1000, 190, 20, 8
    vmax = max(m["down"] for m in mp.values()) / 3600 or 1
    pw = w - label_w - 160
    svg = [f'<svg viewBox="0 0 {w} {len(mp)*(bh+gap)+4}" class="chart">']
    for i, (k, m) in enumerate(mp.items()):
        y = i * (bh + gap) + 2
        x = label_w
        svg.append(f'<text x="{label_w-6}" y="{y+bh*0.72}" text-anchor="end" class="lbl">{k} {esc(m["desc"])}</text>')
        for s in down_states:
            v = m["st"][s] / 3600
            if v:
                bw = v / vmax * pw
                svg.append(f'<rect x="{x:.1f}" y="{y}" width="{bw:.1f}" height="{bh}" fill="{STATE_COL[s]}"><title>{k} {s}: {hm(v)}</title></rect>')
                x += bw
        svg.append(f'<text x="{x+5:.1f}" y="{y+bh*0.72}" class="val">{m["down"]/3600:.2f} h → A {m["A"]:.2%}</text>')
    svg.append("</svg>")
    tot_down = sum(m["down"] for m in mp.values())
    by_state = {s: sum(m["st"][s] for m in mp.values()) for s in down_states}
    worst = min(mp.items(), key=lambda kv: kv[1]["A"])
    ex = "2042240" if "2042240" in mp else next(iter(mp))
    e = mp[ex]
    es = {k: m["st"]["Estop activated"] / 3600 for k, m in mp.items()}
    drive = {k: (m["st"]["Motor drive fault"] + m["st"]["Ethernet/IP fault"]) for k, m in mp.items()}
    hdr = "".join(f'<th class="r">{esc(s)}</th>' for s in down_states)
    return f"""
<section class="page">
  <h1 style="font-size:20px">CP-2 week {WEEK}: OEE availability by MP (Dive Deep export)</h1>
  <div class="sub">Page 4 of 4: time in each state per measuring point (MP), from the OEE Dive Deep export. Export values are seconds; shown here in hours.</div>
  <div class="card"><h2>Downtime by cause (hours)</h2>
    <div class="keys">{''.join(f'<span><span class="sw" style="background:{STATE_COL[s]}"></span>{esc(s)}</span>' for s in down_states)}</div>
    {''.join(svg)}</div>
  <div class="card"><h2>State time per MP</h2>
    <table class="leg"><tr><th>MP</th><th class="r">Running h</th><th class="r">Stopped h</th><th class="r">Run Time h</th>{hdr}<th class="r">Downtime h</th><th class="r">PPT h</th><th class="r">A</th></tr>
    {''.join(trs)}</table></div>
  <div class="row">
    <div class="card"><h2>How to read the export</h2><ul class="find">
      <li><b>PPT column = seconds in that state.</b> Every row's PPT adds up to the MP's Planned Production Time. Example {ex}: {hm(e["ppt"]/3600)} PPT.</li>
      <li><b>Run Time is filled only on Running and Stopped rows.</b> Run Time = Running + Stopped ({e["st"]["Running"]:,.0f} + {e["st"]["Stopped"]:,.0f} = {e["rt"]:,.0f} s for {ex}). "Stopped" is idle with no fault, so it does not hurt availability.</li>
      <li><b>The "1" in the A column</b> marks a row as uptime (Running or Stopped). Fault rows are blank there and have Run Time 0.</li>
      <li><b>A = Run Time ÷ PPT.</b> {ex}: {e["rt"]:,.0f} ÷ {e["ppt"]:,.0f} = {e["A"]:.2%}. Every second of fault time lowers A.</li>
      <li><b>OEE, P and Q are blank and the container columns are 0</b> because no carton counts are sent for these MPs, so only A can be calculated.</li>
      <li><b>"Not Used" = 0 s</b>: no time was marked as unscheduled this week.</li></ul></div>
    <div class="card"><h2>What the numbers say</h2><ul class="find">
      <li><b>Total CP-2 downtime: {tot_down/3600:.1f} h</b>, mostly jams ({by_state.get("Jam detected",0)/3600:.1f} h) and e-stops ({by_state.get("Estop activated",0)/3600:.1f} h).</li>
      <li><b>{worst[0]} {esc(worst[1]["desc"])} is lowest at {worst[1]["A"]:.2%}</b>: {hm(worst[1]["st"]["Jam detected"]/3600)} of jams (see page 3 for the photo-eyes) and {hm(worst[1]["st"]["Estop activated"]/3600)} of e-stops.</li>
      <li><b>E-stop time is nearly identical on 2042105, 2042260 and 2042320</b> ({', '.join(f'{es[k]:.2f} h' for k in ('2042105','2042260','2042320') if k in es)}) because they share e-stop zones 2G/2H. One pull of PC02315-1 stops all three, so the real loss is about {max(es.get(k,0) for k in ('2042105','2042260','2042320')):.1f} h, not the sum.</li>
      <li><b>Motor drive + Ethernet/IP fault rows are the VFD drop-outs</b> on page 2: {', '.join(f'{k} {hm(v/3600)}' for k, v in drive.items() if v) or 'none this week'}. The dashboard splits each outage between these two labels.</li>
      <li><b>2042100 SIOC had {hm(mp["2042100"]["down"]/3600) if "2042100" in mp else "–"} of downtime</b> (A ≈ 100%).</li></ul></div>
  </div>
</section>"""


def build_extra(g):
    global OEE_SRC, WEEK
    OEE_SRC, WEEK = g["OEE_SRC"], g["WEEK"]
    return page3(g) + page4(g)
