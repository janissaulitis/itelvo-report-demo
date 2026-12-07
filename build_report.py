"""
Support team weekly report: rebuilds everything from raw exports.

Run:  python build_report.py                    (latest week in the data)
      python build_report.py --week 2026-11-16  (a specific week, Monday)

Input folder (raw_exports/):  shifts_export.csv, tickets_export.csv, agents.csv
Output folder (output/):      manager_briefing.pdf / .html, agent_week_report.csv,
                              data_issues.csv, checks.csv, run_log.txt
Raw files are never edited: each run copies them to archive/<date_time>/ first.

ALL DEMO DATA IS INVENTED.
"""
import argparse, csv, datetime as dt, html, shutil, sys
from collections import defaultdict
from pathlib import Path

# ---------------------------------------------------------------- settings
SETTINGS = {
    "long_hours_week": 45,      # flag: week hours above this
    "slow_reply_multiplier": 1.5,  # flag: avg response > team avg x this
    "low_output_share": 0.6,    # flag: closed/hour < team rate x this
    "min_hours_output_check": 20,  # only check output if worked at least this
    "long_shift_hours": 13,     # data check: single shift longer than this
}
REQUIRED = {
    "shifts_export.csv": ["Agent_ID", "Shift_date", "Clock_in", "Clock_out", "Break_min"],
    "tickets_export.csv": ["Ticket_ID", "Agent_ID", "Channel", "Language", "Created", "First_reply", "Status"],
    "agents.csv": ["Agent_ID", "Name", "Team_lead", "Shift", "Language"],
}
log_lines = []
def log(msg):
    print(msg); log_lines.append(msg)


# ---------------------------------------------------------------- step 1: load + archive
def load(raw_dir: Path, archive_root: Path):
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    arch = archive_root / stamp
    arch.mkdir(parents=True, exist_ok=True)
    data = {}
    for name, cols in REQUIRED.items():
        path = raw_dir / name
        if not path.exists():
            sys.exit(f"STOP: missing input file {path}. Nothing was published.")
        shutil.copy2(path, arch / name)
        with open(path, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        missing = [c for c in cols if c not in (rows[0].keys() if rows else [])]
        if missing:
            sys.exit(f"STOP: {name} is missing columns {missing}. Nothing was published.")
        data[name] = rows
        log(f"Loaded {name}: {len(rows)} rows (archived to {arch})")
    return data


# ---------------------------------------------------------------- step 2: clean
def parse_date(s):
    s = s.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y"):
        try:
            return dt.datetime.strptime(s, fmt).date(), fmt != "%Y-%m-%d"
        except ValueError:
            pass
    return None, False

def parse_dt(s):
    try:
        return dt.datetime.strptime(s.strip(), "%Y-%m-%d %H:%M")
    except ValueError:
        return None

def week_start(d):
    return d - dt.timedelta(days=d.weekday())

def clean_shifts(rows, issues):
    out, seen, converted = [], set(), 0
    for i, r in enumerate(rows, start=2):
        d, was_text = parse_date(r["Shift_date"])
        converted += was_text
        agent = r["Agent_ID"].strip()
        rec = {"row": i, "agent": agent, "date": d, "hours": None, "counted": 0.0, "issue": ""}
        if d is None:
            rec["issue"] = "Unreadable date"
        elif not r["Clock_out"].strip():
            rec["issue"] = "Missing clock-out"
        elif (agent, d) in seen:
            rec["issue"] = "Duplicate shift"
        else:
            t_in = dt.datetime.strptime(r["Clock_in"], "%H:%M")
            t_out = dt.datetime.strptime(r["Clock_out"], "%H:%M")
            raw = ((t_out - t_in).total_seconds() / 3600) % 24       # wraps past midnight
            rec["hours"] = round(raw - float(r["Break_min"]) / 60, 2)
            rec["counted"] = rec["hours"]
            if rec["hours"] > SETTINGS["long_shift_hours"]:
                rec["issue"] = "Shift over limit"                    # counted, but checked
        if d is not None:
            seen.add((agent, d))
        if rec["issue"]:
            issues.append(["shifts_export.csv", i, agent, str(d), rec["issue"],
                           "counted, team lead to check" if rec["issue"] == "Shift over limit" else "not counted"])
        out.append(rec)
    log(f"Shifts: {converted} text dates converted to real dates")
    return out, converted

def clean_tickets(rows, known_agents, issues):
    out, seen = [], set()
    for i, r in enumerate(rows, start=2):
        c, f = parse_dt(r["Created"]), parse_dt(r["First_reply"])
        rec = {"row": i, "id": r["Ticket_ID"], "agent": r["Agent_ID"].strip(), "channel": r["Channel"],
               "status": r["Status"], "created": c, "resp": None, "valid": False, "issue": ""}
        if r["Ticket_ID"] in seen:
            rec["issue"] = "Duplicate ticket"
        elif rec["agent"] not in known_agents:
            rec["issue"] = "Unknown agent"
        elif c is None or f is None:
            rec["issue"] = "Unreadable timestamp"
        else:
            rec["resp"] = round((f - c).total_seconds() / 60, 1)
            if rec["resp"] < 0:
                rec["issue"] = "Negative response time"
        seen.add(r["Ticket_ID"])
        rec["valid"] = rec["issue"] == ""
        if not rec["valid"]:
            issues.append(["tickets_export.csv", i, rec["agent"], r["Ticket_ID"], rec["issue"], "held back"])
        out.append(rec)
    return out


# ---------------------------------------------------------------- step 3: weekly numbers + flags
def weekly(shifts, tickets, agents, week):
    per = {a: {"shifts": 0, "hours": 0.0, "closed": 0, "emails": 0, "resp": [], "missing_out": 0} for a in agents}
    for s in shifts:
        if s["date"] and week_start(s["date"]) == week and s["agent"] in per:
            p = per[s["agent"]]
            p["hours"] += s["counted"]
            p["shifts"] += s["counted"] > 0
            p["missing_out"] += s["issue"] == "Missing clock-out"
    all_resp = []
    for t in tickets:
        if t["valid"] and week_start(t["created"].date()) == week:
            p = per[t["agent"]]
            p["closed"] += t["status"] == "Closed"
            p["emails"] += t["channel"] == "Email"
            p["resp"].append(t["resp"]); all_resp.append(t["resp"])
    team = {
        "shifts": sum(p["shifts"] for p in per.values()),
        "hours": round(sum(p["hours"] for p in per.values()), 2),
        "closed": sum(p["closed"] for p in per.values()),
        "emails": sum(p["emails"] for p in per.values()),
        "resp": sum(all_resp) / len(all_resp) if all_resp else None,
    }
    team["rate"] = team["closed"] / team["hours"] if team["hours"] else 0
    rows = []
    for a, p in per.items():
        resp = sum(p["resp"]) / len(p["resp"]) if p["resp"] else None
        rate = p["closed"] / p["hours"] if p["hours"] else 0
        flags = []
        if p["hours"] > SETTINGS["long_hours_week"]: flags.append("Long hours")
        if p["missing_out"]: flags.append("Missing clock-out")
        if resp is not None and team["resp"] and resp > team["resp"] * SETTINGS["slow_reply_multiplier"]:
            flags.append("Slow replies")
        if p["hours"] >= SETTINGS["min_hours_output_check"] and rate < team["rate"] * SETTINGS["low_output_share"]:
            flags.append("Low output")
        rows.append({"week": week, "agent": a, "name": agents[a]["Name"], "lead": agents[a]["Team_lead"],
                     "shifts": p["shifts"], "hours": round(p["hours"], 2), "closed": p["closed"],
                     "emails": p["emails"], "resp": resp, "rate": rate, "flags": flags})
    return rows, team


# ---------------------------------------------------------------- step 4: self-checks
def run_checks(raw, shifts, tickets, issues, weeks_data):
    checks = []
    def add(name, ok, detail):
        checks.append([name, "PASS" if ok else "FAIL", detail])
    n_t = len(raw["tickets_export.csv"]); used = sum(t["valid"] for t in tickets)
    held = sum(1 for i in issues if i[0] == "tickets_export.csv")
    add("Ticket rows reconcile", used + held == n_t, f"{used} used + {held} held back = {n_t} received")
    n_s = len(raw["shifts_export.csv"])
    add("Shift rows reconcile", len(shifts) == n_s, f"{len(shifts)} processed of {n_s} received")
    total_hours = round(sum(s["counted"] for s in shifts), 2)
    week_hours = round(sum(team["hours"] for _, team in weeks_data.values()), 2)
    add("Hours total matches weekly totals", abs(total_hours - week_hours) < 0.01,
        f"raw {total_hours} h = sum of weeks {week_hours} h")
    neg = sum(1 for t in tickets if t["valid"] and t["resp"] < 0)
    add("No negative response times used", neg == 0, f"{neg} found in used rows")
    future = sum(1 for t in tickets if t["valid"] and t["created"] > dt.datetime.now())
    add("No future dates used", future == 0, f"{future} found in used rows")
    ids = [t["id"] for t in tickets if t["valid"]]
    add("No duplicate tickets used", len(ids) == len(set(ids)), f"{len(ids) - len(set(ids))} duplicates in used rows")
    return checks


# ---------------------------------------------------------------- step 5: outputs
def svg_bars_vertical(labels, values, highlight_idx, fmt, w=300, h=150, title=""):
    pad_l, pad_b, pad_t = 8, 22, 18
    mx = max(values) * 1.15 or 1
    bw = (w - pad_l * 2) / len(values)
    parts = [f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="{html.escape(title)}">']
    parts.append(f'<line x1="{pad_l}" y1="{h-pad_b}" x2="{w-pad_l}" y2="{h-pad_b}" class="axis"/>')
    for i, (lab, v) in enumerate(zip(labels, values)):
        bh = (h - pad_b - pad_t) * v / mx
        x = pad_l + i * bw + bw * 0.22
        cls = "bar-hi" if i == highlight_idx else "bar"
        parts.append(f'<path d="M{x},{h-pad_b} v{-bh+4} q0,-4 4,-4 h{bw*0.56-8} q4,0 4,4 v{bh-4} z" class="{cls}"/>')
        parts.append(f'<text x="{x+bw*0.28}" y="{h-pad_b-bh-5}" class="val">{fmt(v)}</text>')
        parts.append(f'<text x="{x+bw*0.28}" y="{h-6}" class="lab">{lab}</text>')
    parts.append("</svg>")
    return "".join(parts)

def svg_agent_bars(rows, team_rate, w=330, h=250):
    rows = sorted(rows, key=lambda r: r["rate"])
    pad_l, pad_r, pad_t = 52, 34, 6
    rh = (h - pad_t - 16) / len(rows)
    mx = max(r["rate"] for r in rows) * 1.1
    sx = lambda v: pad_l + (w - pad_l - pad_r) * v / mx
    p = [f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="Closed tickets per hour by agent">']
    tx = sx(team_rate)
    p.append(f'<line x1="{tx}" y1="{pad_t}" x2="{tx}" y2="{h-14}" class="ref"/>')
    for i, r in enumerate(rows):
        y = pad_t + i * rh
        flagged = "Low output" in r["flags"]
        x2 = sx(r["rate"])
        p.append(f'<text x="{pad_l-6}" y="{y+rh*0.68}" class="lab-r">{html.escape(r["name"])}</text>')
        p.append(f'<path d="M{pad_l},{y+rh*0.18} h{x2-pad_l-3} q3,0 3,3 v{rh*0.64-6} q0,3 -3,3 h{-(x2-pad_l-3)} z" class="{"bar-crit" if flagged else "bar"}"/>')
        p.append(f'<text x="{x2+4}" y="{y+rh*0.68}" class="val-l">{r["rate"]:.2f}</text>')
    p.append(f'<text x="{tx}" y="{h-3}" class="lab">team {team_rate:.2f}</text>')
    p.append("</svg>")
    return "".join(p)

def fmt_resp(v):
    return "" if v is None else f"{v:.1f} min"

def pct(a, b):
    return (a - b) / b * 100 if b else 0

def delta(cur, prev, unit="", lower_is_better=False, decimals=0):
    if prev is None or cur is None:
        return '<span class="d-neutral">no previous week</span>'
    d = pct(cur, prev)
    good = (d < 0) if lower_is_better else (d > 0)
    if abs(d) < 1:
        return '<span class="d-neutral">about the same as last week</span>'
    cls = "d-good" if good else "d-bad"
    arrow = "▲" if d > 0 else "▼"
    return f'<span class="{cls}">{arrow} {abs(d):.0f}% vs last week</span>'

def build_html(week, rows, team, prev_team, trend, issues_week, checks, sources, generated):
    week_end = week + dt.timedelta(days=6)
    flagged = [r for r in rows if r["flags"]]
    slow = sorted([r for r in rows if "Slow replies" in r["flags"]], key=lambda r: -r["resp"])
    # talking points, written from the numbers
    tp = []
    tp.append(f"The team closed <b>{team['closed']:,}</b> tickets in <b>{team['hours']:,.0f}</b> hours "
              f"({team['rate']:.2f} per hour)" + (f", {pct(team['closed'], prev_team['closed']):+.0f}% on last week." if prev_team else "."))
    if team["resp"] is not None:
        s = f"Average first reply took <b>{team['resp']:.1f} min</b>"
        if prev_team and prev_team["resp"]:
            s += f" ({pct(team['resp'], prev_team['resp']):+.0f}% vs last week)"
        if slow:
            s += f"; the rise comes mostly from {html.escape(slow[0]['name'])} at {slow[0]['resp']:.0f} min"
        tp.append(s + ".")
    if flagged:
        parts = []
        for r in flagged:
            for f in r["flags"]:
                detail = {"Long hours": f"{r['hours']:.0f} h", "Slow replies": f"{r['resp']:.0f} min",
                          "Low output": f"{r['rate']:.2f}/h", "Missing clock-out": "fix record"}[f]
                parts.append(f"{html.escape(r['name'])} ({f.lower()}, {detail})")
        tp.append(f"<b>{len(flagged)} agent{'s' if len(flagged) != 1 else ''}</b> to check with team leads: " + "; ".join(parts) + ".")
    else:
        tp.append("No agent needs a check this week.")

    kpis = [
        ("Hours worked", f"{team['hours']:,.0f}", delta(team["hours"], prev_team and prev_team["hours"])),
        ("Tickets closed", f"{team['closed']:,}", delta(team["closed"], prev_team and prev_team["closed"])),
        ("Avg first reply", f"{team['resp']:.1f} min", delta(team["resp"], prev_team and prev_team["resp"], lower_is_better=True)),
        ("Agents flagged", f"{len(flagged)} of {len(rows)}", '<span class="d-neutral">see list below</span>'),
    ]
    kpi_html = "".join(f'<div class="kpi"><div class="k-lab">{a}</div><div class="k-val">{b}</div><div class="k-d">{c}</div></div>' for a, b, c in kpis)

    tl = [t[0].strftime("%d %b") for t in trend]
    hi = [t[0] for t in trend].index(week)
    chart_closed = svg_bars_vertical(tl, [t[1]["closed"] for t in trend], hi, lambda v: f"{v:,}", title="Tickets closed per week")
    chart_resp = svg_bars_vertical(tl, [t[1]["resp"] for t in trend], hi, lambda v: f"{v:.1f}", title="Average first reply per week")
    chart_agents = svg_agent_bars(rows, team["rate"])

    att = "".join(
        f'<tr><td><b>{html.escape(r["name"])}</b> <span class="muted">{r["agent"]} · {html.escape(r["lead"])}</span></td>'
        f'<td>{"".join(f"<span class=chip>{f}</span>" for f in r["flags"])}</td>'
        f'<td class="num">{r["hours"]:.1f} h</td><td class="num">{r["closed"]}</td>'
        f'<td class="num">{fmt_resp(r["resp"])}</td></tr>'
        for r in flagged) or '<tr><td colspan="5">Nothing to check this week.</td></tr>'

    passed = sum(c[1] == "PASS" for c in checks)
    src = "".join(f'<div class="src"><div class="s-name">{n}</div><div class="s-num">{a:,} rows received</div>'
                  f'<div class="muted">{b} held back this week</div></div>' for n, a, b in sources)

    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="color-scheme" content="light only"><meta name="darkreader-lock">
<title>Support team weekly briefing · {week:%d %b %Y}</title>
<style>
@page {{ size: A4; margin: 12mm; }}
:root {{ --ink:#191919; --ink2:#666; --line:#e6e6e6; --bg:#fff; --tint:#f6f7f9;
  --series:#257de0; --series-soft:#bcd5f3; --crit:#d93a3b; --good:#0e7a26; --bad:#c2410c; }}
* {{ box-sizing:border-box; }}
body {{ font-family: Arial, Helvetica, sans-serif; color:var(--ink); background:var(--bg); margin:0; font-size:10.5pt; }}
.wrap {{ max-width: 186mm; margin: 0 auto; }}
header {{ display:flex; justify-content:space-between; align-items:flex-end; border-bottom:2px solid var(--ink); padding-bottom:6px; }}
h1 {{ font-size:17pt; margin:0; }} .sub {{ color:var(--ink2); font-size:9.5pt; }}
.demo {{ color:var(--crit); font-weight:bold; font-size:9pt; text-align:right; }}
.kpis {{ display:grid; grid-template-columns:repeat(4,1fr); gap:8px; margin:12px 0; }}
.kpi {{ background:var(--tint); border-radius:8px; padding:9px 10px; }}
.k-lab {{ font-size:8.5pt; color:var(--ink2); text-transform:uppercase; letter-spacing:.04em; }}
.k-val {{ font-size:19pt; font-weight:bold; margin:2px 0; }} .k-d {{ font-size:8.5pt; }}
.d-good {{ color:var(--good); }} .d-bad {{ color:var(--bad); }} .d-neutral {{ color:var(--ink2); }}
h2 {{ font-size:11pt; margin:12px 0 6px; }}
.tp li {{ margin-bottom:4px; line-height:1.35; }}
.grid2 {{ display:grid; grid-template-columns:1fr 1fr; gap:14px; }}
.card {{ border:1px solid var(--line); border-radius:8px; padding:8px 10px; }}
.card h3 {{ font-size:9.5pt; margin:0 0 4px; }}
.axis {{ stroke:#bbb; stroke-width:1; }} .bar {{ fill:var(--series-soft); }} .bar-hi {{ fill:var(--series); }}
.bar-crit {{ fill:var(--crit); }} .ref {{ stroke:var(--ink); stroke-width:1; stroke-dasharray:3 3; }}
svg text {{ font-family: Arial, sans-serif; fill:var(--ink); }}
.val {{ font-size:9px; text-anchor:middle; }} .lab {{ font-size:8.5px; text-anchor:middle; fill:var(--ink2); }}
.lab-r {{ font-size:8.5px; text-anchor:end; fill:var(--ink2); }} .val-l {{ font-size:8.5px; paint-order:stroke; stroke:#fff; stroke-width:3px; }}
table {{ width:100%; border-collapse:collapse; font-size:9.5pt; }}
td {{ border-bottom:1px solid var(--line); padding:5px 4px; vertical-align:top; }} .num {{ text-align:right; white-space:nowrap; }}
.chip {{ display:inline-block; border:1px solid var(--crit); color:var(--crit); border-radius:10px; padding:0 7px; font-size:8.5pt; margin-right:3px; }}
.muted {{ color:var(--ink2); font-size:8.5pt; }}
.srcs {{ display:grid; grid-template-columns:repeat(3,1fr) 1.2fr; gap:8px; }}
.src {{ background:var(--tint); border-radius:8px; padding:7px 9px; }} .s-name {{ font-weight:bold; font-size:9pt; }} .s-num {{ font-size:9pt; }}
.ok {{ background:#e8f5ec; }}
@media (max-width: 600px) {{ .kpis {{ grid-template-columns:1fr 1fr; }} .grid2 {{ grid-template-columns:1fr; }} .srcs {{ grid-template-columns:1fr 1fr; }} header {{ flex-direction:column; align-items:flex-start; }} }} footer {{ margin-top:10px; color:var(--ink2); font-size:8pt; border-top:1px solid var(--line); padding-top:5px; }}
</style></head><body><div class="wrap">
<header><div><h1>Support team weekly briefing</h1>
<div class="sub">Week {week:%d}–{week_end:%d %B %Y} · {len(rows)} agents</div></div>
<div class="demo">DEMO · all data invented</div></header>
<div class="kpis">{kpi_html}</div>
<h2>Talking points</h2><ul class="tp">{"".join(f"<li>{t}</li>" for t in tp)}</ul>
<div class="grid2">
 <div><div class="card"><h3>Tickets closed per week</h3>{chart_closed}</div>
      <div class="card" style="margin-top:8px"><h3>Average first reply per week (min, lower is better)</h3>{chart_resp}</div></div>
 <div class="card"><h3>Closed tickets per hour, this week</h3>{chart_agents}
  <div class="muted">Red: below 60% of the team rate. Dashed line: team average.</div></div>
</div>
<h2>Needs attention</h2>
<table><tr class="muted"><td>Agent</td><td>Flag</td><td class="num">Hours</td><td class="num">Closed</td><td class="num">Avg reply</td></tr>{att}</table>
<div class="muted" style="margin-top:3px">Flags are prompts for the team lead to check, not verdicts.</div>
<h2>Data health: three sources, one report</h2>
<div class="srcs">{src}<div class="src ok"><div class="s-name">Automatic checks</div><div class="s-num">{passed} of {len(checks)} PASS</div>
<div class="muted">{issues_week} row{"" if issues_week == 1 else "s"} held back this week, listed with reasons</div></div></div>
<footer>Generated automatically by build_report.py on {generated:%d.%m.%Y %H:%M} from raw exports. Raw files archived unchanged; every number traces back to a row.</footer>
</div></body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="raw_exports"); ap.add_argument("--output", default="output")
    ap.add_argument("--week", help="Monday of the week to report, YYYY-MM-DD (default: latest)")
    ap.add_argument("--no-pdf", action="store_true")
    a = ap.parse_args()
    base = Path(__file__).parent
    raw_dir, out = base / a.input, base / a.output
    out.mkdir(exist_ok=True)
    raw = load(raw_dir, base / "archive")

    agents = {r["Agent_ID"]: r for r in raw["agents.csv"]}
    issues = []
    shifts, converted = clean_shifts(raw["shifts_export.csv"], issues)
    tickets = clean_tickets(raw["tickets_export.csv"], set(agents), issues)

    weeks = sorted({week_start(s["date"]) for s in shifts if s["date"]})
    weeks_data = {w: weekly(shifts, tickets, agents, w) for w in weeks}
    week = dt.date.fromisoformat(a.week) if a.week else weeks[-1]
    if week not in weeks_data:
        sys.exit(f"STOP: week {week} not in data ({', '.join(map(str, weeks))}).")

    checks = run_checks(raw, shifts, tickets, issues, weeks_data)
    if any(c[1] == "FAIL" for c in checks):
        for c in checks: log(" | ".join(c))
        sys.exit("STOP: a self-check failed. The briefing was NOT published.")

    # CSV outputs
    with open(out / "agent_week_report.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["Week", "Agent_ID", "Name", "Team_lead", "Shifts", "Hours", "Tickets_closed",
                                       "Emails_handled", "Avg_first_reply_min", "Closed_per_hour", "Flags"])
        for wk in weeks:
            for r in weeks_data[wk][0]:
                w.writerow([wk, r["agent"], r["name"], r["lead"], r["shifts"], r["hours"], r["closed"], r["emails"],
                            "" if r["resp"] is None else round(r["resp"], 1), round(r["rate"], 2), "; ".join(r["flags"]) or "OK"])
    with open(out / "data_issues.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["Source", "Row", "Agent", "Date_or_ticket", "Issue", "What happens"]); w.writerows(issues)
    with open(out / "checks.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["Check", "Result", "Detail"]); w.writerows(checks)

    rows, team = weeks_data[week]
    prev = weeks[weeks.index(week) - 1] if weeks.index(week) > 0 else None
    prev_team = weeks_data[prev][1] if prev else None
    iw = sum(1 for s in shifts if s["issue"] and s["date"] and week_start(s["date"]) == week) + \
         sum(1 for t in tickets if not t["valid"] and t["created"] and week_start(t["created"].date()) == week)
    sources = [
        ("Time tracking (shifts)", len(raw["shifts_export.csv"]), sum(1 for s in shifts if s["issue"] and s["date"] and week_start(s["date"]) == week)),
        ("Helpdesk (tickets, emails)", len(raw["tickets_export.csv"]), sum(1 for t in tickets if not t["valid"] and t["created"] and week_start(t["created"].date()) == week)),
        ("Agent list (HR)", len(raw["agents.csv"]), 0),
    ]
    page = build_html(week, rows, team, prev_team, [(w_, weeks_data[w_][1]) for w_ in weeks], iw, checks, sources, dt.datetime.now())
    (out / "manager_briefing.html").write_text(page, encoding="utf-8")
    log(f"Week {week}: {team['closed']} closed, {team['hours']} h, avg reply {team['resp']:.1f} min, "
        f"{sum(1 for r in rows if r['flags'])} flagged")
    for c in checks: log(" | ".join(c))

    if not a.no_pdf:
        try:
            from playwright.sync_api import sync_playwright
            import subprocess
            def _render(p):
                kw = {"executable_path": "/usr/bin/google-chrome"} if Path("/usr/bin/google-chrome").exists() else {}
                b = p.chromium.launch(**kw); pg = b.new_page()
                pg.goto((out / "manager_briefing.html").resolve().as_uri())
                pg.pdf(path=str(out / "manager_briefing.pdf"), format="A4", print_background=True, prefer_css_page_size=True)
                b.close()
            with sync_playwright() as p:
                try:
                    _render(p)
                except Exception:
                    # first run on a new machine: download the PDF browser once, then retry
                    subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], check=False)
                    _render(p)
            log("PDF written: output/manager_briefing.pdf")
        except Exception as e:
            log(f"PDF skipped ({e}); open output/manager_briefing.html and print to PDF instead.")
    (out / "run_log.txt").write_text("\n".join(log_lines), encoding="utf-8")


if __name__ == "__main__":
    main()
