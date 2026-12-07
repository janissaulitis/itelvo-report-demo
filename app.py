"""
Upload app for the weekly support report.
Run:  streamlit run app.py
Upload the three raw exports (or use the demo files), pick a week, and get the
manager briefing PDF, the per-agent report, the data issues and the self-checks.
ALL DEMO DATA IS INVENTED.
"""
import subprocess, sys, tempfile, shutil
from pathlib import Path
import pandas as pd
import streamlit as st

HERE = Path(__file__).parent
FILES = {"shifts_export.csv": "Time tracking export (shifts)",
         "tickets_export.csv": "Helpdesk export (tickets)",
         "agents.csv": "Agent list"}

st.set_page_config(page_title="Weekly support report", layout="wide")
st.title("Weekly support report")
st.caption("DEMO · all data invented · raw files are never edited")

use_demo = st.toggle("Use the demo files", value=True)
uploads = {}
if not use_demo:
    cols = st.columns(3)
    for col, (name, label) in zip(cols, FILES.items()):
        uploads[name] = col.file_uploader(label, type="csv", key=name)

if st.button("Build report", type="primary"):
    work = Path(tempfile.mkdtemp())
    raw = work / "raw"; out = work / "out"; raw.mkdir()
    for name in FILES:
        if use_demo:
            shutil.copy(HERE / "raw_exports" / name, raw / name)
        elif uploads.get(name) is None:
            st.error(f"Missing file: {FILES[name]}"); st.stop()
        else:
            (raw / name).write_bytes(uploads[name].getvalue())
    run = subprocess.run([sys.executable, str(HERE / "build_report.py"), "--input", str(raw), "--output", str(out)]
                         + (["--week", st.session_state["week"]] if st.session_state.get("week") else []),
                         capture_output=True, text=True)
    st.session_state["result"] = (run.returncode, run.stdout + run.stderr, out)

if "result" in st.session_state:
    code, logtext, out = st.session_state["result"]
    if code != 0:
        st.error("Report NOT published: a check failed or a file was wrong. Details below.")
        st.code(logtext); st.stop()
    checks = pd.read_csv(out / "checks.csv")
    report = pd.read_csv(out / "agent_week_report.csv")
    issues = pd.read_csv(out / "data_issues.csv")
    weeks = sorted(report["Week"].unique())
    st.selectbox("Week (Monday)", weeks, index=len(weeks) - 1, key="week",
                 help="Change the week, then press Build report again")
    passed = (checks["Result"] == "PASS").sum()
    st.success(f"Report built · {passed} of {len(checks)} checks PASS · {len(issues)} rows held back with reasons")

    pdf = out / "manager_briefing.pdf"
    c1, c2, c3 = st.columns(3)
    if pdf.exists():
        c1.download_button("Download manager briefing (PDF)", pdf.read_bytes(), "manager_briefing.pdf", "application/pdf")
    else:
        c1.download_button("Download briefing (open and print to PDF)", (out / "manager_briefing.html").read_bytes(),
                           "manager_briefing.html", "text/html")
    c2.download_button("Per-agent report (CSV)", (out / "agent_week_report.csv").read_bytes(), "agent_week_report.csv")
    c3.download_button("Data issues (CSV)", (out / "data_issues.csv").read_bytes(), "data_issues.csv")

    st.subheader("Manager briefing")
    st.components.v1.html((out / "manager_briefing.html").read_text(encoding="utf-8"), height=1150, scrolling=True)
    with st.expander("Self-checks"):
        st.dataframe(checks, hide_index=True, use_container_width=True)
    with st.expander("Rows held back"):
        st.dataframe(issues, hide_index=True, use_container_width=True)
    with st.expander("All weeks, per agent"):
        st.dataframe(report, hide_index=True, use_container_width=True)
