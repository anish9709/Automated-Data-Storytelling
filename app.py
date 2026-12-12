import hashlib
import json
import os
from datetime import datetime
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
from dotenv import load_dotenv

import llm
from analytics import ALL, GRAINS, anomaly_at, build_facts, fmt, measure, periods_of, series
from loader import load_workbook

HERE = Path(__file__).parent
load_dotenv(HERE / ".env")
CFG = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
LOG = HERE / "story_log.json"


def setting(name, default=""):
    """Reads from .env / environment locally, or from Streamlit secrets when deployed."""
    if os.getenv(name):
        return os.getenv(name)
    try:
        return st.secrets.get(name, default)
    except Exception:
        return default


@st.cache_data(show_spinner="Reading the Excel workbook (the first time takes about 30 seconds)...")
def load_default(path, modified):
    return load_workbook(path)


@st.cache_data(show_spinner="Reading your uploaded workbook...")
def load_upload(data):
    return load_workbook(data)


@st.cache_data(show_spinner=False)
def get_facts(dash_name, grain, period, filters_key, source_key, _df, _meta, _periods):
    dash = next(d for d in CFG["dashboards"] if d["name"] == dash_name)
    return build_facts(_df, dash, CFG, _meta, grain, period, _periods, json.loads(filters_key))


def log_decision(record):
    history = json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else []
    record["version"] = 1 + sum(r["dashboard"] == record["dashboard"] and r["period"] == record["period"] for r in history)
    history.append(record)
    LOG.write_text(json.dumps(history, indent=2, ensure_ascii=False), encoding="utf-8")


def trend_chart(scope, name, grain, periods, period):
    m = CFG["metrics"][name]
    ser = series(scope, m, grain)
    end = len(periods) if period == ALL else periods.index(period) + 1
    rows = []
    for i in range(end):
        if periods[i] in ser:
            rows.append({"Period": periods[i], name: ser[periods[i]],
                         "Flagged": anomaly_at(ser, periods, i, m["format"], CFG, grain) is not None})
    data = pd.DataFrame(rows)
    y = alt.Y(f"{name}:Q", axis=alt.Axis(format="%" if m["format"] == "percent" else "~s"))
    line = alt.Chart(data).mark_line(point=True).encode(x=alt.X("Period:N", sort=None), y=y, tooltip=["Period", name])
    flagged = alt.Chart(data[data["Flagged"]]).mark_point(size=170, color="red", filled=True).encode(
        x=alt.X("Period:N", sort=None), y=y)
    return (line + flagged).properties(height=230)


st.set_page_config(page_title="Automated Data Storytelling", layout="wide")
st.title("📊 Automated Data Storytelling")
st.caption(CFG["report_name"])

# ---------- Sidebar: data ----------
with st.sidebar:
    upload = st.file_uploader("AdventureWorks Excel file (optional)", type=["xlsx"],
                              help="Leave empty to use the file that came with the project.")
try:
    if upload:
        df, meta = load_upload(upload.getvalue())
        source_name = upload.name
    else:
        path = HERE / CFG["data_file"]
        df, meta = load_default(str(path), path.stat().st_mtime)
        source_name = path.name
except Exception as err:
    st.error(f"Could not read the data: {err}")
    st.stop()
source_key = f"{source_name}-{len(df)}"

with st.sidebar:
    grain = st.radio("Compare by", list(GRAINS), index=list(GRAINS).index(CFG["default_grain"]), horizontal=True)
    all_periods = periods_of(df, grain)
    period = st.selectbox("Period", [ALL] + all_periods[::-1], index=1,
                          help="'All time' matches the totals shown in Power BI. A single period adds comparisons and anomalies.")
    filters = {}
    for col in CFG["filter_columns"]:
        picked = st.multiselect(col, sorted(df[col].dropna().astype(str).unique()))
        if picked:
            filters[col] = picked
    audience = st.radio("Audience", list(llm.AUDIENCES), horizontal=True)
    tone = st.selectbox("Tone", ["Neutral", "Formal", "Simple"])
    focus = st.text_input("Focus (optional)", placeholder="e.g. profit in the reseller channel")
    chosen = st.multiselect("Dashboards", [d["name"] for d in CFG["dashboards"]],
                            default=[d["name"] for d in CFG["dashboards"]])
    llm_cfg = llm.settings_from(setting)
    ready, label = llm.describe(llm_cfg)
    st.caption(f"AI model: {label}" if ready else "No AI model configured: running in demo mode (template text).")
    generate = st.button("Generate stories", type="primary", width="stretch")

scope_df = df
for col, vals in filters.items():
    scope_df = scope_df[scope_df[col].astype(str).isin(vals)]

# ---------- Check against Power BI ----------
with st.expander("✅ Check the app's numbers against your Power BI report (all data, no filters)"):
    rows = []
    for name, ref in CFG["reference_totals"].items():
        m = CFG["metrics"][name]
        value = measure(df, m)
        ok = abs(value - ref["value"]) <= ref["tolerance"]
        rows.append({"Metric": name, "App": fmt(value, m["format"]), "Power BI": fmt(ref["value"], m["format"]),
                     "Result": "✅ matches" if ok else "ℹ️ differs by definition", "Why": "" if ok else ref.get("note", "")})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption("Power BI values were typed in from your dashboard screenshots (see reference_totals in config.json).")

if scope_df[scope_df[GRAINS[grain][0]] == period].empty if period != ALL else scope_df.empty:
    st.warning("No data for this period and filter selection.")
    st.stop()

stories = st.session_state.setdefault("stories", {})
approved, everything = [], []
dashboards = [(n, d) for n, d in enumerate(CFG["dashboards"], start=1) if d["name"] in chosen]
filters_key = json.dumps(filters, sort_keys=True)

# ---------- Generate (one call per dashboard) ----------
prompts = {}
for number, dash in dashboards:
    facts = get_facts(dash["name"], grain, period, filters_key, source_key, scope_df, meta, all_periods)
    if facts:
        prompt = llm.build_prompt(facts, audience, tone, focus)
        key = hashlib.md5(json.dumps([prompt, filters], sort_keys=True).encode()).hexdigest()[:10]
        prompts[number] = (prompt, key)

if generate:
    bar = st.progress(0.0, text="Starting...")
    for step, (number, dash) in enumerate(dashboards):
        if number not in prompts:
            continue
        prompt, key = prompts[number]
        bar.progress(step / len(dashboards), text=f"Writing Dashboard {number}: {dash['name']} ...")
        try:
            text = llm.generate_story(prompt, llm_cfg) if ready else llm.demo_story(prompt)
            stories[key] = {"text": text, "status": "Draft", "demo": not ready}
            st.session_state[f"edit_{key}"] = text
        except Exception as err:
            stories[key] = {"error": str(err)}
    bar.empty()

# ---------- One section per dashboard ----------
for number, dash in dashboards:
    st.divider()
    st.header(f"Dashboard {number}: {dash['name']}")
    if number not in prompts:
        st.info("No data for this dashboard with the current period and filters.")
        continue
    prompt, key = prompts[number]
    st.caption(f"Source: {source_name} | Period: {period} | Filters: {prompt['applied_filters']} | "
               f"Data covers {prompt['data_covers']}")
    for issue in prompt["data_quality_issues"]:
        st.warning(f"Data quality: {issue}")

    kpis = [f for f in prompt["facts"] if f["type"] == "kpi"]
    for row in range(0, len(kpis), 4):
        for col, fact in zip(st.columns(4), kpis[row:row + 4]):
            change = fact.get("change_vs_previous_period", "")
            col.metric(fact["metric"], fact["value"], change if change[:1] in ("+", "-") else None,
                       help=fact["definition"])

    story = stories.get(key)
    if not story:
        st.info("Click **Generate stories** in the sidebar.")
    elif "error" in story:
        st.error(f"The AI call failed: {story['error']}")
    else:
        st.markdown(story["text"])
        if story.get("demo"):
            st.info("Demo text: no AI model was used, so the AI checks are skipped. Add an API key in .env for real stories.")
        else:
            for warning in llm.check_story(story["text"], prompt):
                st.error(f"Review needed. {warning}")
        st.write(f"Status: **{story['status']}**")
        with st.expander("Edit, approve or reject"):
            st.session_state.setdefault(f"edit_{key}", story["text"])
            edited = st.text_area("Story text", key=f"edit_{key}", height=300)
            reviewer = st.text_input("Reviewer name", key=f"who_{key}")
            ok_col, no_col = st.columns(2)
            ok = ok_col.button("Approve", key=f"ok_{key}", disabled=not reviewer)
            no = no_col.button("Reject", key=f"no_{key}", disabled=not reviewer)
            if ok or no:
                story.update(text=edited, status="Approved" if ok else "Rejected")
                log_decision({"dashboard": dash["name"], "status": story["status"], "reviewer": reviewer,
                              "time": datetime.now().isoformat(timespec="seconds"), "period": period, "grain": grain,
                              "filters": filters, "audience": audience, "story": edited, "evidence": prompt["facts"]})
                st.rerun()
        block = (f"## Dashboard {number}: {dash['name']}\n_Period: {period} | Audience: {audience} | "
                 f"Filters: {prompt['applied_filters']} | Status: {story['status']}_\n\n{story['text']}")
        everything.append(block)
        if story["status"] == "Approved":
            approved.append(block)

    with st.expander("Evidence: charts, calculations and the JSON sent to the AI"):
        dash_scope = scope_df
        for c, vals in dash.get("filters", {}).items():
            dash_scope = dash_scope[dash_scope[c].isin(vals)]
        for name in dash.get("trend", []):
            st.markdown(f"**{name} by {grain}** (red dot = crossed the anomaly threshold)")
            st.altair_chart(trend_chart(dash_scope, name, grain, all_periods, period), width="stretch")
        for fact in (f for f in prompt["facts"] if f["type"] == "breakdown"):
            st.markdown(f"**{fact['metric']} by {fact['dimension']}** ({fact['segments_in_total']} segments, top shown) [{fact['id']}]")
            st.dataframe(pd.DataFrame(fact["top_segments"]), hide_index=True, width="stretch")
        st.json(prompt, expanded=False)

if everything:
    st.divider()
    left, right = st.columns(2)
    left.download_button("⬇️ Download all stories (drafts included)", "\n\n".join(everything), "stories_all.md")
    right.download_button("⬇️ Download approved stories only", "\n\n".join(approved) or "No approved stories yet.",
                          "stories_approved.md", disabled=not approved)
