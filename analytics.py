"""All numbers are calculated here, in plain pandas. The AI model never does any maths."""
import pandas as pd

ALL = "All time"
GRAINS = {  # grain name: (column in the flat table, periods per year)
    "Fiscal Quarter": ("Fiscal Quarter", 4),
    "Fiscal Year": ("Fiscal Year", 1),
    "Month": ("_Month", 12),
}


def fmt(value, kind, currency="", signed=False):
    if value is None or pd.isna(value):
        return "not available"
    sign = "-" if value < 0 else ("+" if signed else "")
    if kind == "percent":
        return f"{sign}{abs(value) * 100:.2f}%"
    return f"{sign}{currency}{abs(value):,.0f}"


def change_text(now, before, kind):
    if now is None or before is None:
        return "not available"
    if kind == "percent":
        return f"{(now - before) * 100:+.2f} percentage points"
    if before <= 0:
        return "not meaningful (previous value was zero or negative)"
    pct = f"{(now - before) / before * 100:+.1f}%"
    return pct + (" (turned negative)" if now < 0 else "")


def _rows(df, m):
    ex = m.get("exclude")
    return df[~df[m["column"]].isin(ex)] if ex else df


def measure(df, m):
    if df.empty:
        return None
    if m["agg"] == "sum":
        return float(df[m["column"]].sum())
    if m["agg"] == "rows":
        return float(len(df))
    if m["agg"] == "distinct":
        return float(_rows(df, m)[m["column"]].nunique())
    den = df[m["denominator"]].sum()
    return float(df[m["numerator"]].sum() / den) if den else None


def grouped(df, by, m):
    """The measure for every value of column `by`, as a Series."""
    if df.empty:
        return pd.Series(dtype=float)
    if m["agg"] == "sum":
        return df.groupby(by)[m["column"]].sum()
    if m["agg"] == "rows":
        return df.groupby(by).size().astype(float)
    if m["agg"] == "distinct":
        return _rows(df, m).groupby(by)[m["column"]].nunique().astype(float)
    g = df.groupby(by)[[m["numerator"], m["denominator"]]].sum()
    return (g[m["numerator"]] / g[m["denominator"]].where(g[m["denominator"]] != 0))


def periods_of(df, grain):
    return sorted(df[GRAINS[grain][0]].dropna().unique())


def series(df, m, grain):
    return grouped(df, GRAINS[grain][0], m).dropna().to_dict()


def anomaly_at(ser, periods, i, kind, cfg, grain):
    """Compares period i with the average of the periods before it. Returns None, or a dict if it crosses the threshold."""
    n_base = cfg["baseline_periods"][grain]
    history = [ser[periods[i - k]] for k in range(1, n_base + 1) if i - k >= 0 and periods[i - k] in ser]
    now = ser.get(periods[i])
    if now is None or len(history) < min(3, n_base):
        return None
    base = sum(history) / len(history)
    if kind == "percent":
        gap = (now - base) * 100
        flagged = abs(gap) >= cfg["anomaly_threshold_pp"]
        text, rule = f"{gap:+.2f} percentage points", f"{cfg['anomaly_threshold_pp']} percentage points"
    else:
        if base <= 0:  # a percentage of a zero or negative baseline would mislead
            return None
        gap = (now - base) / base * 100
        flagged = abs(gap) >= cfg["anomaly_threshold_pct"]
        text, rule = f"{gap:+.1f}%", f"{cfg['anomaly_threshold_pct']}%"
    if not flagged:
        return None
    return {"direction": "spike" if gap > 0 else "drop", "baseline": base, "deviation": text,
            "rule": f"deviation from the average of the previous {len(history)} periods is at least {rule}"}


def data_quality(df, scope, meta, dash, cfg, grain, all_periods, period):
    issues = list(meta["model_issues"])
    col = GRAINS[grain][0]
    cal, data_end = meta["calendar"], df["Date"].max()
    latest = all_periods[-1]
    cal_end = cal.loc[cal[col] == latest, "Date"].max()
    if pd.notna(cal_end) and data_end < cal_end - pd.Timedelta(days=3) and period in (ALL, latest):
        issues.append(f"{latest} is incomplete: the data ends on {data_end:%d %b %Y} but the period runs to "
                      f"{cal_end:%d %b %Y}. Figures and changes for {latest} may be understated.")
    used = set()
    for name in dash["metrics"]:
        m = cfg["metrics"][name]
        used |= {m[k] for k in ("column", "numerator", "denominator") if k in m}
    used |= {b["dimension"] for b in dash.get("breakdowns", [])}
    for c in sorted(used):
        k = int(scope[c].isna().sum())
        if k:
            issues.append(f"{k:,} rows have no value in {c}.")
    have = set(scope[col].dropna())
    if have:
        lo, hi = all_periods.index(min(have)), all_periods.index(max(have))
        gaps = [p for p in all_periods[lo:hi + 1] if p not in have]
        if gaps:
            issues.append("No sales in the current filter selection for: " + ", ".join(map(str, gaps[:6])))
    return issues


def build_facts(df, dash, cfg, meta, grain, period, all_periods, user_filters):
    """The JSON-ready facts for one dashboard. Each fact has an ID that the story must cite as evidence."""
    cur_sym, col = cfg["currency"], GRAINS[grain][0]
    lag = GRAINS[grain][1]
    scope = df
    for c, vals in dash.get("filters", {}).items():
        scope = scope[scope[c].isin(vals)]
    whole = period == ALL
    i = None if whole else all_periods.index(period)
    prev = all_periods[i - 1] if i else None
    last_year = all_periods[i - lag] if (i is not None and i >= lag) else None
    cur = scope if whole else scope[scope[col] == period]
    if cur.empty:
        return None
    prev_df = scope[scope[col] == prev] if prev else None
    facts = []

    def add(kind, **details):
        facts.append({"id": f"F{len(facts) + 1}", "type": kind, **details})

    for name in dash["metrics"]:
        m = cfg["metrics"][name]
        kind, ser = m["format"], series(scope, m, grain)
        now = measure(cur, m)
        fact = {"metric": name, "definition": m["definition"], "value": fmt(now, kind, cur_sym)}
        if not whole:
            before, ly = ser.get(prev), ser.get(last_year)
            fact.update(previous_period=prev, previous_value=fmt(before, kind, cur_sym) if prev else "not available",
                        change_vs_previous_period=change_text(now, before, kind),
                        same_period_last_year=last_year or "not available",
                        last_year_value=fmt(ly, kind, cur_sym), change_vs_last_year=change_text(now, ly, kind))
            hit = anomaly_at(ser, all_periods, i, kind, cfg, grain)
            if hit:
                fact["anomaly"] = {"direction": hit["direction"], "baseline_average": fmt(hit["baseline"], kind, cur_sym),
                                   "deviation": hit["deviation"], "rule": hit["rule"]}
        add("kpi", **fact)

    window = dash.get("trend_points", cfg["trend_points"])
    end = len(all_periods) if whole else i + 1
    shown = all_periods[max(0, end - window):end]
    for name in dash.get("trend", []):
        m = cfg["metrics"][name]
        kind, ser = m["format"], series(scope, m, grain)
        trend = {p: fmt(ser.get(p), kind, cur_sym) if p in ser else "no sales" for p in shown}
        extra = {}
        if dash.get("trend_yoy"):
            ps = all_periods
            extra["year_on_year_change"] = {p: change_text(ser.get(p), ser.get(ps[ps.index(p) - lag]), kind)
                                            for p in shown if ps.index(p) >= lag}
        add("trend", metric=name, by=grain, values=trend, **extra)

    for b in dash.get("breakdowns", []):
        dim, m = b["dimension"], cfg["metrics"][b["metric"]]
        kind = m["format"]
        now_s = grouped(cur, dim, m).dropna()
        now_s = now_s.drop(labels=b.get("exclude_segments", []), errors="ignore")
        if now_s.empty:
            continue
        before_s = grouped(prev_df, dim, m).dropna() if prev_df is not None and len(prev_df) else None
        additive = m["agg"] in ("sum", "rows") or b.get("shares", False)
        total = now_s.sum() if additive else None
        segments = []
        for seg, v in now_s.sort_values(ascending=False).head(b.get("top_n", 5)).items():
            item = {"segment": str(seg), "value": fmt(v, kind, cur_sym)}
            if total:
                item["share_of_total"] = f"{v / total * 100:.1f}%"
            if before_s is not None:
                item["change_vs_previous_period"] = (change_text(v, before_s[seg], kind) if seg in before_s
                                                     else "no sales in the previous period")
            sub = cur[cur[dim] == seg]
            for extra_name in b.get("extra_metrics", []):
                if extra_name in cfg["metrics"]:
                    em = cfg["metrics"][extra_name]
                    item[extra_name] = fmt(measure(sub, em), em["format"], cur_sym)
                else:
                    item[extra_name] = str(sub[extra_name].iloc[0])
            segments.append(item)
        details = {"metric": b["metric"], "dimension": dim, "segments_in_total": int(len(now_s)),
                   "total_of_listed_segments": fmt(total, kind, cur_sym) if total else None, "top_segments": segments}
        if additive and before_s is not None:
            diff = now_s.sub(before_s, fill_value=0).dropna()
            whole_change = diff.sum()
            movers = []
            for seg, d in diff.reindex(diff.abs().sort_values(ascending=False).index).head(3).items():
                movers.append({"segment": str(seg), "change_amount": fmt(d, kind, cur_sym, signed=True),
                               **({"share_of_total_change": f"{d / whole_change * 100:.0f}%"} if whole_change else {})})
            details["total_change_vs_previous_period"] = fmt(whole_change, kind, cur_sym, signed=True)
            details["largest_movers_vs_previous_period"] = movers
        add("breakdown", **{k: v for k, v in details.items() if v is not None})

    covered = f"{df['Date'].min():%d %b %Y} to {df['Date'].max():%d %b %Y}"
    return {"dashboard": dash["name"], "dashboard_content": dash["description"], "period": period, "period_type": grain,
            "comparison_period": prev, "applied_filters": {**user_filters, **dash.get("filters", {})} or "none",
            "business_context": cfg["business_context"] or "None provided", "data_covers": covered,
            "data_quality_issues": data_quality(df, scope, meta, dash, cfg, grain, all_periods, period),
            "facts": facts}
