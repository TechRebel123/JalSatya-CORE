"""Reads the live meter's files and turns them into alerts (simple rules, demo-sized thresholds)."""
import os, pandas as pd

LIVE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "live")
LEAK_SECONDS = 90      # water flowing non-stop this long raises a leak alert. A real system would use hours.
FLOW_ON = 0.3          # L/min above which the tap counts as open
OFFLINE_SECONDS = 20   # no reading for this long = device offline

def read(name):
    try: return pd.read_csv(os.path.join(LIVE_DIR, name), parse_dates=["received"])
    except Exception: return pd.DataFrame(columns=["received", "flow_lpm", "total_l", "reason"])

def live_alerts(v, r, now=None):
    now = now or pd.Timestamp.now(); out = []
    if not r.empty:
        g = r.assign(t=r.received.dt.floor("s")).groupby(["t", "reason"]).size().reset_index(name="n")
        for x in g.tail(10).itertuples():
            out.append(dict(time=x.t, start=x.t, end=x.t, type="Blocked message", severity="High", active=(now - x.t).total_seconds() < 60,
                            reason=f"{x.reason}" + (f" (x{x.n})" if x.n > 1 else "") + ". It never reached the records."))
    if not v.empty:
        t, f, i = v.received.tolist(), v.flow_lpm.tolist(), 0
        while i < len(v):
            if f[i] > FLOW_ON:
                j = i
                while j + 1 < len(v) and f[j + 1] > FLOW_ON and (t[j + 1] - t[j]).total_seconds() <= 6: j += 1
                dur = (t[j] - t[i]).total_seconds() + 2
                if dur >= LEAK_SECONDS:
                    out.append(dict(time=t[i] + pd.Timedelta(seconds=LEAK_SECONDS), start=t[i], end=t[j], type="Possible leak (continuous flow)",
                                    severity="Medium", active=(j == len(v) - 1 and (now - t[j]).total_seconds() < 8),
                                    reason=f"Water has flowed without stopping for {dur:.0f} seconds (alert after {LEAK_SECONDS} s)."))
                i = j + 1
            else: i += 1
        age = (now - v.received.iloc[-1]).total_seconds()
        if age > OFFLINE_SECONDS:
            out.append(dict(time=v.received.iloc[-1] + pd.Timedelta(seconds=OFFLINE_SECONDS), start=v.received.iloc[-1], end=now, type="Device offline",
                            severity="Medium", active=True, reason=f"No reading for {age:.0f} seconds."))
    return sorted(out, key=lambda a: a["time"])

def live_status(alerts):
    if any(a["active"] and a["type"] != "Device offline" for a in alerts): return "red"
    if any(a["active"] for a in alerts): return "amber"
    return "green"
