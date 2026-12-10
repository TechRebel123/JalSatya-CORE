import os
import altair as alt
import numpy as np, pandas as pd, streamlit as st
from data_gen import *
from detect import run_detection, evaluate
from zone_map import build_zones, zone_map_html
import auth, billing, live_data

st.set_page_config(page_title="JalSatya dashboard", layout="wide")

UI_ZOOM = 0.7        # size of the main page. 1 = normal, 0.5 = browser at 50%. Raise it for bigger text.
SIDEBAR_ZOOM = 0.9   # size of the left panel (Scenario, Time)
CHART_H = 380        # height of every graph
MAP_HEIGHT = 440     # height of the zone map

if UI_ZOOM != 1 or SIDEBAR_ZOOM != 1:
    st.markdown(f"""<style>
    [data-testid="stMainBlockContainer"], .block-container {{ zoom: {UI_ZOOM}; }}
    [data-testid="stSidebarContent"] {{ zoom: {SIDEBAR_ZOOM}; }}
    [data-testid="stSidebar"] {{ width: {21 * SIDEBAR_ZOOM}rem !important; min-width: {21 * SIDEBAR_ZOOM}rem !important;
                                max-width: {21 * SIDEBAR_ZOOM}rem !important; }}
    </style>""", unsafe_allow_html=True)

def show_html(html, height):
    """Show an HTML page in a frame. Newer Streamlit has st.iframe; older versions use components.html."""
    if hasattr(st, "iframe"):
        st.iframe(html, height=height)
    else:
        import streamlit.components.v1 as components
        components.html(html, height=height)

def maps_key(typed=""):
    """Google Maps API key: typed in the sidebar, else the GOOGLE_MAPS_API_KEY env var or Streamlit secret."""
    if typed.strip(): return typed.strip()
    if os.environ.get("GOOGLE_MAPS_API_KEY"): return os.environ["GOOGLE_MAPS_API_KEY"]
    try: return str(st.secrets.get("GOOGLE_MAPS_API_KEY", ""))
    except Exception: return ""

@st.cache_data
def load(scn):
    d = generate(scn); return d, run_detection(d)

@st.cache_data
def all_results():
    rows = []
    for s in SCENARIOS[1:]:
        d, det = load(s); e = evaluate(d, det)
        rows.append({"Scenario": s, "Detected": e["detected"],
                     "Time to detect (hours)": e["hours"], "False alarms": e["false_alarms"]})
    d, det = load("Normal")
    rows.insert(0, {"Scenario": "Normal (no attack)", "Detected": "n/a", "Time to detect (hours)": None,
                    "False alarms": len(det["alerts"])})
    return pd.DataFrame(rows)

def show_chart(ch):
    try: st.altair_chart(ch, width="stretch")
    except TypeError: st.altair_chart(ch, use_container_width=True)

RED = "#E24B4A"

def _finish(ch):
    """Full width of its column, and drag to pan / scroll to zoom like the pressure graph."""
    return ch.properties(width="container", height=CHART_H,
                         autosize=alt.AutoSizeParams(type="fit-x", contains="padding")).interactive()

def where_text(a):
    zones = sorted({m // PER_ZONE + 1 for m in a["meters"]})
    names = ", ".join(meter_name(m) for m in a["meters"][:3]) + (f" +{len(a['meters']) - 3} more" if len(a["meters"]) > 3 else "")
    return ("Zone " + ", ".join(map(str, zones)) if len(zones) < 4 else f"{len(zones)} zones") + " · " + names

def _highlight(a, lo, t, ymax):
    """Red window from the estimated start to detection, a dashed line at detection, and a label saying what and where."""
    on, de = time_of(a["onset"]), time_of(a["t"])
    if a["type"] == T_BYPASS: de = time_of(t)
    what = f"{a['type'].split(' (')[0]} began ~{on:%H:%M}, detected {time_of(a['t']):%H:%M}"
    where = where_text(a)
    frac = (a["onset"] - lo) / max(1, t - lo)
    right = frac > 0.5
    win = alt.Chart(pd.DataFrame({"a": [on], "b": [de]})).mark_rect(color=RED, opacity=0.16).encode(x="a:T", x2="b:T")
    rule = alt.Chart(pd.DataFrame({"b": [time_of(a["t"])]})).mark_rule(color=RED, strokeDash=[4, 3], strokeWidth=2).encode(x="b:T")
    def line(text, dy):
        return alt.Chart(pd.DataFrame({"x": [on if right else de], "y": [ymax], "text": [text]})).mark_text(
            align="right" if right else "left", baseline="top", dx=-6 if right else 6, dy=dy, color=RED, fontSize=12, fontWeight="bold"
        ).encode(x="x:T", y="y:Q", text="text:N")
    txt = [line(what, 2), line(where, 18)]
    return [win, rule, *txt]

def lines_chart(df, names=None, colors=None, extra=(), band=None, ytitle="L/hour", xfmt="%a %H:%M", ymin=None):
    """Line chart with the legend above the plot, so the series names are never cut off."""
    df = df.copy(); df.index.name = "time"
    names = names or list(df.columns)
    colors = colors or ["#378ADD", "#E24B4A", "#1D9E75", "#EF9F27"][:len(names)]
    long = df[names].reset_index().melt("time", var_name="series", value_name="value")
    x = alt.X("time:T", title=None, axis=alt.Axis(format=xfmt, labelAngle=0, tickCount=8))
    lines = alt.Chart(long).mark_line(strokeWidth=2).encode(
        x=x, y=alt.Y("value:Q", title=ytitle, scale=alt.Scale(domainMin=ymin) if ymin is not None else alt.Undefined),
        color=alt.Color("series:N", scale=alt.Scale(domain=names, range=colors),
                        legend=alt.Legend(orient="top", title=None, direction="horizontal", labelLimit=0, symbolType="stroke", labelFontSize=12)),
        strokeDash=alt.StrokeDash("series:N", scale=alt.Scale(domain=names, range=[[1, 0]] + [[6, 4]] * (len(names) - 1)), legend=None))
    layers = []
    if band is not None:
        b = band.copy(); b.index.name = "time"
        layers.append(alt.Chart(b.reset_index()).mark_area(opacity=0.15, color="#378ADD").encode(x=x, y="lo:Q", y2="hi:Q"))
    return _finish(alt.layer(*layers, lines, *extra))

def _window(t, days=2):
    lo = max(0, t - days * STEPS_PER_DAY); return lo, [time_of(i) for i in range(lo, t + 1)]

def usage_chart(d, det, m, t, alert=None, days=2):
    lo, idx = _window(t, days)
    rep = pd.Series(d["reported"][lo:t+1, m], idx).rolling(4, min_periods=1).sum()
    exp = pd.Series(det["E"][lo:t+1, m], idx).rolling(4, min_periods=1).sum()
    df = pd.DataFrame({"Reported (L/hour)": rep, "Expected normal (L/hour)": exp})
    band = pd.DataFrame({"lo": (exp * 0.4 - 0.5).clip(lower=0), "hi": exp * 1.6 + 0.5})
    extra = _highlight(alert, lo, t, float(max(band.hi.max(), rep.max()))) if alert and alert["onset"] >= lo else ()
    return lines_chart(df, ["Reported (L/hour)", "Expected normal (L/hour)"], [RED, "#378ADD"], extra, band)

def zone_chart(d, z, t, alert, days=2):
    lo, idx = _window(t, days)
    sl = slice(z * PER_ZONE, (z + 1) * PER_ZONE)
    sup = pd.Series(d["supply"][lo:t+1, z], idx).rolling(4, min_periods=1).sum()
    rep = pd.Series(d["reported"][lo:t+1, sl].sum(1), idx).rolling(4, min_periods=1).sum()
    df = pd.DataFrame({f"Water supplied to Zone {z+1} (L/hour)": sup, f"Sum of Zone {z+1} meters (L/hour)": rep})
    extra = _highlight(alert, lo, t, float(sup.max())) if alert["onset"] >= lo else ()
    return lines_chart(df, list(df.columns), ["#378ADD", RED], extra)

def bypass_chart(d, t, alert):
    rj = d["rejected"]; rj = rj[rj.t <= t].copy(); rj["time"] = rj.t.map(time_of).dt.floor("h")
    lo = max(0, t - 2 * STEPS_PER_DAY)
    bars = alt.Chart(rj).mark_bar().encode(
        x=alt.X("time:T", title=None, axis=alt.Axis(format="%a %H:%M", labelAngle=0)), y=alt.Y("count():Q", title="Rejected messages per hour"),
        color=alt.Color("kind:N", scale=alt.Scale(domain=["bad signature", "replayed sequence"], range=[RED, "#EF9F27"]),
                        legend=alt.Legend(orient="top", title=None, direction="horizontal", labelLimit=0)))
    return _finish(alt.layer(*_highlight(alert, lo, t, 4), bars))

def alert_for(m, visible):
    hits = [a for a in visible if m in a["meters"]]
    return hits[-1] if hits else None

def live_markers(r, df, ymax):
    """Red dashed line plus a label on the live graph at every moment a message was blocked."""
    if r.empty: return []
    rr = r[(r.received >= df.index.min() - pd.Timedelta(seconds=2))].copy()
    if rr.empty: return []
    rr["t"] = rr.received.dt.floor("s")
    g = rr.groupby(["t", "reason"]).size().reset_index(name="n")
    g["rank"] = [i % 3 for i in range(len(g))]
    g["label"] = [f"{a.reason} x{a.n}" if a.n > 1 else a.reason for a in g.itertuples()]
    g["y"] = ymax * (1 - 0.07 * g["rank"])
    rule = alt.Chart(g).mark_rule(color=RED, strokeDash=[4, 3], strokeWidth=2).encode(x="t:T")
    txt = alt.Chart(g).mark_text(align="right", baseline="top", dx=-6, color=RED, fontSize=12, fontWeight="bold").encode(x="t:T", y="y:Q", text="label:N")
    return [rule, txt]

def live_extra(r, df, ymax, alerts):
    layers = live_markers(r, df, ymax)
    leaks = [a for a in alerts if a["type"].startswith("Possible leak") and a["end"] >= df.index.min()]
    if leaks:
        w = pd.DataFrame({"a": [max(a["start"], df.index.min()) for a in leaks], "b": [a["end"] for a in leaks]})
        layers.append(alt.Chart(w).mark_rect(color=RED, opacity=0.16).encode(x="a:T", x2="b:T"))
        lab = pd.DataFrame({"x": w["a"], "y": [ymax * 0.9] * len(w), "text": ["Continuous flow: possible leak"] * len(w)})
        layers.append(alt.Chart(lab).mark_text(align="left", baseline="top", dx=5, color=RED, fontSize=12, fontWeight="bold").encode(x="x:T", y="y:Q", text="text:N"))
    return layers

def _frag(f):
    return st.fragment(run_every=2)(f) if hasattr(st, "fragment") else f

@_frag
def live_panel(admin=False):
    v, r = live_data.read("valid.csv"), live_data.read("rejected.csv")
    st.subheader("Live meter: ESP32 + flow sensor" if admin else "My meter (live)")
    if v.empty and r.empty:
        st.info("Waiting for the device. Start the bridge in a terminal:  python live_bridge.py --http   (or --simulate to test without hardware)")
        return
    now = pd.Timestamp.now(); al = live_data.live_alerts(v, r, now)
    blocked = [a for a in al if a["type"] == "Blocked message" and a["active"]]
    if blocked:
        st.error("🚨 " + (f"Blocked at {blocked[-1]['time']:%H:%M:%S}: {blocked[-1]['reason']}" if admin else "A fake message for your meter was blocked. Your readings and bill are not affected."))
    elif admin and not r.empty:
        st.caption(f"Last blocked message: {r.received.iloc[-1]:%H:%M:%S}, {r.reason.iloc[-1]}")
    for a in al:
        if a["active"] and a["type"].startswith("Possible leak"): st.warning(f"⚠️ {a['reason']} Check for a leak or an open tap.")
    if v.empty: return
    last = v.iloc[-1]; age = (now - last.received).total_seconds()
    cols = st.columns(5 if admin else 3)
    cols[0].metric("Device", "Connected" if age < 8 else "Offline", help=f"Last reading {age:.0f} seconds ago")
    cols[1].metric("Flow now", f"{last.flow_lpm:.1f} L/min")
    cols[2].metric("Total used" if admin else "Used this session", f"{last.total_l:.2f} L")
    if admin: cols[3].metric("Accepted", len(v)); cols[4].metric("Rejected", len(r))
    df = v.tail(60).set_index("received")[["flow_lpm"]].rename(columns={"flow_lpm": "Flow (L/min)"})
    ymax = max(float(df["Flow (L/min)"].max()), 1.0) * 1.08
    show_chart(lines_chart(df, ["Flow (L/min)"], ["#378ADD"], live_extra(r, df, ymax, al), ytitle="L/min", xfmt="%H:%M:%S", ymin=0))
    st.caption("Red dashed lines mark blocked messages. A red window marks continuous flow. Every reading is signed by the meter, and the gateway accepts it only if the signature is valid and the sequence number is new.")
    if admin and al:
        st.write("**Live alerts**")
        st.dataframe(pd.DataFrame([{"time": a["time"].strftime("%H:%M:%S"), "severity": a["severity"], "type": a["type"], "detail": a["reason"]}
                                   for a in reversed(al[-8:])]), hide_index=True)

@_frag
def customer_alerts():
    v, r = live_data.read("valid.csv"), live_data.read("rejected.csv"); al = live_data.live_alerts(v, r)
    st.subheader("Alerts for your meter")
    if not al: st.success("No alerts. Your meter is working normally."); return
    for a in reversed(al[-8:]):
        text = {"Blocked message": f"A fake or repeated message ({a['reason'].split('.')[0]}) was blocked. Your readings and bill are not affected.",
                "Device offline": "Your meter has not sent a reading for a while. Your last reading is kept."}.get(a["type"], a["reason"] + " Check for a leak or an open tap.")
        with st.expander(f"{'🔴' if a['severity'] == 'High' else '🟠'} {a['time']:%H:%M:%S} · {a['type']}", expanded=a["active"]): st.write(text)

@_frag
def customer_bill():
    base = billing.history_kl(load("Normal")[0]); v = live_data.read("valid.csv")
    kl = base + (float(v.total_l.iloc[-1]) if not v.empty else 0.0) / 1000
    bill, rows = billing.compute_bill(kl)
    leak = any(a["active"] and a["type"].startswith("Possible leak") for a in live_data.live_alerts(v, live_data.read("rejected.csv")))
    st.subheader("My bill")
    c1, c2, c3 = st.columns(3)
    c1.metric("Usage this cycle", f"{kl:.3f} kL"); c2.metric("Bill so far", f"Rs {bill:.2f}"); c3.metric("Status", "Leak warning" if leak else "Billed")
    st.dataframe(pd.DataFrame(rows + [{"Slab": "Fixed meter charge", "Usage (kL)": None, "Rate (Rs/kL)": None, "Amount (Rs)": billing.FIXED}]), hide_index=True)
    st.caption(f"Earlier usage this cycle: {base:.3f} kL (simulated history). Live usage is added as water flows. The tariff is illustrative, not a real utility rate.")

def customer_app(user):
    with st.sidebar:
        st.title("JalSatya"); st.caption(f"Your meter: {user['meter']}"); st.divider(); auth.sidebar_user(user)
    st.title(f"Welcome, {user['name']}")
    t1, t2, t3 = st.tabs(["My meter", "My bill", "Alerts"])
    with t1: live_panel(False)
    with t2: customer_bill()
    with t3: customer_alerts()

user = auth.require_login()
if user["role"] == "customer":
    customer_app(user); st.stop()

with st.sidebar:
    st.title("JalSatya")
    st.caption("Team SUDO · HELIOS 2026")
    scn = st.selectbox("Scenario", SCENARIOS)
    d, det = load(scn)
    t = st.slider("Time", TRAIN_STEPS, T - 1, T - 1, help="Drag to replay the day")
    st.write(f"**{time_of(t):%d %b %Y, %H:%M}**")
    st.caption("Synthetic data. The first 2 days are the verified baseline the model learns from.")
    with st.expander("Map settings"):
        typed_key = st.text_input("Google Maps API key", type="password",
                                  help="Or set the GOOGLE_MAPS_API_KEY environment variable. Without a key the map uses OpenStreetMap.")
    st.divider(); auth.sidebar_user(user)

visible = [a for a in det["alerts"] if a["t"] <= t]
status = {}
for a in visible:
    for m in a["meters"]:
        if a["severity"] == "High" or status.get(m) != "red": status[m] = "red" if a["severity"] == "High" else "amber"
n_red = sum(v == "red" for v in status.values()); n_amb = sum(v == "amber" for v in status.values())

lv, lr = live_data.read("valid.csv"), live_data.read("rejected.csv")
live_al = live_data.live_alerts(lv, lr); live_st = live_data.live_status(live_al)
tab1, tab2, tab3, tab6, tab4, tab5 = st.tabs(["Overview", "Meter grid", "Alerts", "Bills", "Results", "Live meter"])

with tab1:
    if live_st != "green":
        act = [a for a in live_al if a["active"]]
        st.warning("Live meter: " + "; ".join(f"{a['type']} ({a['reason']})" for a in act[-2:]))
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Healthy meters", N_METERS - n_red - n_amb)
    c2.metric("Suspicious", n_amb)
    c3.metric("Alert", n_red)
    gap = det["gap8"][t].mean()
    c4.metric("Supply vs meters gap", f"{gap:.0%}", help="Normal is about 3% (pipe losses)")
    lo = max(0, t - 2 * STEPS_PER_DAY); idx = [time_of(i) for i in range(lo, t + 1)]
    chart = pd.DataFrame({"Water supplied (L/hour)": pd.Series(d["supply"][lo:t+1].sum(1), idx).rolling(4, min_periods=1).sum(),
                          "Sum of meter readings (L/hour)": pd.Series(d["reported"][lo:t+1].sum(1), idx).rolling(4, min_periods=1).sum()})
    st.subheader("Water supplied vs what the meters report")
    chart.index.name = "time"
    show_chart(lines_chart(chart, list(chart.columns), ["#378ADD", RED]))
    st.caption("If the lines separate, something is wrong with the data, even when every meter looks fine on its own.")

with tab2:
    st.subheader("50 meters, 5 zones")
    grid_col, map_col = st.columns([3, 5])
    color = {"red": "#E24B4A", "amber": "#EF9F27"}
    html = ""
    for z in range(N_ZONES):
        html += f"<div style='margin:6px 0 2px;font-size:13px'>Zone {z+1}</div><div style='display:flex;gap:6px;flex-wrap:wrap'>"
        for m in range(z * PER_ZONE, (z + 1) * PER_ZONE):
            html += (f"<div style='width:64px;padding:8px 0;text-align:center;border-radius:6px;font-size:12px;color:#fff;"
                     f"background:{color.get(status.get(m), '#1D9E75')}'>{meter_name(m)}</div>")
        html += "</div>"
    lc = "#6b6b6b" if (lv.empty and lr.empty) else color.get(live_st, "#1D9E75")
    html += (f"<div style='margin:10px 0 2px;font-size:13px'>Live meter (ESP32)</div><div style='display:flex;gap:6px'>"
             f"<div style='width:90px;padding:8px 0;text-align:center;border-radius:6px;font-size:12px;color:#fff;background:{lc}'>LIVE-01</div></div>")
    with grid_col:
        st.markdown(html, unsafe_allow_html=True)
        st.caption("Green healthy, amber suspicious, red alert.")
    key = maps_key(typed_key)
    with map_col:
        show_html(zone_map_html(build_zones(status, det["gap8"][t], N_ZONES, PER_ZONE), key), height=MAP_HEIGHT)
        st.caption("Each dot is a meter. Hover or click a dot or a zone for details. A zone takes the colour of its worst meter." if key else
                   "Showing a fallback map (no Google key). Add a Google Maps API key under Map settings in the sidebar to use Google Maps.")
    m = st.selectbox("Inspect a meter", range(N_METERS), format_func=meter_name,
                     index=(visible[0]["meters"][0] if visible else 0))
    left, right = st.columns(2)
    left.write("**Usage against the model's normal band**")
    with left: show_chart(usage_chart(d, det, m, t, alert_for(m, visible)))
    left.caption("Shaded blue is the model's normal band. The red window marks when a problem started and when it was detected.")
    right.write("**Pressure (bar)**")
    lo = max(0, t - 2 * STEPS_PER_DAY)
    right.line_chart(pd.Series(d["pressure"][lo:t+1, m], [time_of(i) for i in range(lo, t + 1)], name="Pressure"), height=CHART_H)
    st.caption(f"ML anomaly score (Isolation Forest): {det['ml'][t, m]:.2f}. Scores above about 0.6 are unusual.")

with tab3:
    if live_al:
        st.markdown("**Live meter alerts**")
        for a in reversed(live_al[-5:]):
            with st.expander(f"{'🔴' if a['severity'] == 'High' else '🟠'} {a['time']:%H:%M:%S} · {a['severity']} · {a['type']} · LIVE-01", expanded=a["active"]):
                st.write(a["reason"])
    st.subheader(f"Simulated meter alerts up to {time_of(t):%H:%M}")
    if not visible: st.success("No alerts. All meters are behaving normally.")
    for a in reversed(visible):
        icon = "🔴" if a["severity"] == "High" else "🟠"
        with st.expander(f"{icon} {time_of(a['t']):%d %b %H:%M} · {a['severity']} · {a['type']} · {where_text(a)}", expanded=True):
            st.write(a["reason"])
            delay = (a["t"] - a["onset"]) * 0.25
            st.caption(f"Estimated start {time_of(a['onset']):%d %b %H:%M} (found from the data) · detected {time_of(a['t']):%H:%M} · caught {delay:.1f} hours after it began")
            names = ", ".join(meter_name(m) for m in a["meters"][:12]) + ("…" if len(a["meters"]) > 12 else "")
            st.caption(f"Meters: {names}")
            if a["type"] == T_BYPASS:
                show_chart(bypass_chart(d, t, a))
                rj = d["rejected"]; rj = rj[rj.t <= t].assign(time=lambda x: x.t.map(time_of), meter=lambda x: x.meter.map(meter_name))
                st.dataframe(rj[["time", "meter", "kind"]], hide_index=True)
            elif a["type"] == T_TAMPER:
                show_chart(zone_chart(d, a["zone"], t, a))
                st.caption("The gap between supplied water and the meters' total opens when the data was tampered with. The red window marks where and when.")
            else:
                show_chart(usage_chart(d, det, a["meters"][0], t, a))
                st.caption(f"Showing {meter_name(a['meters'][0])}. The red window marks when the problem started and when it was detected.")
            act = {"Tampered data": "Verify these meters on site. Do not shut any valve automatically.",
                   T_THEFT: "Send a field check to the meters listed.", T_DRIFT: "Compare against the verified baseline and inspect the meters. Do not retrain on this data.",
                   T_LEAK: "Notify the household and schedule a leak check.", T_BYPASS: "Keep rejecting. Review the source of these messages."}[a["type"]]
            st.info(f"Suggested action (needs operator approval): {act}")

with tab4:
    st.subheader("Detection results across all scenarios")
    st.dataframe(all_results(), hide_index=True, width="stretch")
    st.caption("Measured on synthetic data with known attack start times. Real validation needs utility data.")
    rj = d["rejected"][d["rejected"].t <= t]
    st.metric("Messages rejected so far (this scenario)", len(rj))
    auth.show_audit()

with tab6:
    st.subheader("Billing")
    live_kl = billing.history_kl(load("Normal")[0]) + (float(lv.total_l.iloc[-1]) if not lv.empty else 0.0) / 1000
    leak_on = any(a["active"] and a["type"].startswith("Possible leak") for a in live_al)
    tbl, held = billing.bills_table(d, det, t, visible, live_kl, leak_on)
    billed = sum(float(x) for x in tbl["Bill (Rs)"] if x != "On hold")
    prov = sum(float(x) for x in tbl["Provisional (Rs)"] if x != "")
    c1, c2, c3 = st.columns(3)
    c1.metric("Billed (30-day estimate)", f"Rs {billed:,.0f}"); c2.metric("Bills on hold", len(held)); c3.metric("Provisional amount on hold", f"Rs {prov:,.0f}")
    st.dataframe(tbl, hide_index=True, height=420, width="stretch")
    st.caption("A bill is put on hold when the meter's data is under suspicion (tampering, theft or drift). The provisional amount comes from the meter's verified baseline. Tariff is illustrative, not a real utility rate.")

with tab5:
    live_panel(True)
