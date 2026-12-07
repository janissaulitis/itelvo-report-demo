# Weekly support report (demo, all data invented)

Rebuilds the weekly support report from three raw exports, checks itself,
and produces a one-page manager briefing.

## Run it
    pip install pandas streamlit playwright && playwright install chromium
    streamlit run app.py            # upload app: drop in 3 CSVs, click Build report
    python build_report.py          # same thing from the command line
    python build_report.py --week 2026-11-16

## Inputs (raw_exports/)
- shifts_export.csv  Agent_ID, Shift_date, Clock_in, Clock_out, Break_min
- tickets_export.csv Ticket_ID, Agent_ID, Channel, Language, Created, First_reply, Status
- agents.csv         Agent_ID, Name, Team_lead, Shift, Language

## Outputs (output/)
manager_briefing.pdf/.html, agent_week_report.csv, data_issues.csv, checks.csv, run_log.txt

## Rules
- Raw files are never edited; each run copies them to archive/<date_time>/.
- Hours = clock-out minus clock-in minus break; shifts past midnight wrap correctly.
- Text dates (DD/MM/YYYY) are converted. Missing clock-out and duplicate shifts: not counted, listed.
- Duplicate tickets, unknown agents, negative response times: held back, listed with reasons.
- Flags: week hours > 45; missing clock-out; avg reply > 1.5x team; closed/hour < 60% of team (20h+).
- Self-checks run every time (rows in = used + held back, hours reconcile, no impossible values).
  If any check fails, nothing is published.

## Verified against the Google Sheet prototype
Rows 3166 used / 13 held back; 2,456.28 h; week 16 Nov: 668 closed, Dario 51.18 h, Kira 44.2 min.
