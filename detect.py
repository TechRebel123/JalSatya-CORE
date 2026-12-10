"""Three detection layers: rules, supply-vs-meters cross-check, Isolation Forest (ML score)."""
import numpy as np, pandas as pd
from numpy.lib.stride_tricks import sliding_window_view
from sklearn.ensemble import IsolationForest
from data_gen import *

def _roll(x, w):
    cs = np.vstack([np.zeros((1, x.shape[1])), np.cumsum(x, 0)])
    idx = np.arange(x.shape[0]); lo = np.maximum(0, idx + 1 - w)
    return cs[idx + 1] - cs[lo]

def _onset(a, R, E):
    """Estimate when a problem started, from the data only (a change-point fit on usage minus expected usage)."""
    t, typ, ms = a["t"], a["type"], a["meters"]
    if typ == T_BYPASS: return t
    lo = max(0, t - (300 if typ == T_DRIFT else 96))
    e = (R[lo:t+1, ms] - E[lo:t+1, ms]).sum(1); n = len(e); best, bs = -1.0, max(0, n - 4)
    for s in range(0, n - 3):
        if typ == T_DRIFT:                                   # slow decline: ramp starting at s
            x = np.maximum(0, np.arange(n) - s).astype(float); den = (x * x).sum()
            if den == 0: continue
            num = (x * e).sum()
            if num >= 0: continue
            sc = num * num / den
        else:                                                # sudden change: step at s
            num = e[s:].sum()
            if (typ == T_LEAK and num <= 0) or (typ != T_LEAK and num >= 0): continue
            sc = num * num / (n - s)
        if sc > best: best, bs = sc, s
    return int(lo + bs)

def run_detection(d):
    R, P, S = d["reported"], d["pressure"], d["supply"]
    hrs = (np.arange(T) % STEPS_PER_DAY) // 4
    tr = R[:TRAIN_STEPS]
    gprof = np.array([tr[hrs[:TRAIN_STEPS] == h].mean() for h in range(24)]); gprof /= gprof.mean()
    E = tr.mean(0)[None, :] * gprof[hrs][:, None]               # expected usage from verified baseline
    E8 = _roll(E, 8)
    r8 = (_roll(R, 8) + 1) / (E8 + 1)
    r96 = (_roll(R, 96) + 1) / (_roll(E, 96) + 1)
    Zrep = R.reshape(T, N_ZONES, PER_ZONE).sum(2)
    gap8 = (_roll(S, 8) - _roll(Zrep, 8)) / np.maximum(_roll(S, 8), 1)
    alerts, tamper_meters = [], set()
    live = np.arange(T) >= TRAIN_STEPS

    # 1) tampered data: several meters near zero in one zone while zone supply is normal
    near0 = (r8 < 0.2) & (E8 > 4)
    for z in range(N_ZONES):
        cnt = near0[:, z*PER_ZONE:(z+1)*PER_ZONE].sum(1)
        cond = (cnt >= 3) & (gap8[:, z] > 0.15) & live
        cond[1:] &= cond[:-1]; cond[0] = False
        ts = np.where(cond)[0]
        if len(ts):
            t = ts[0]; w = near0[t:t+9, z*PER_ZONE:(z+1)*PER_ZONE].any(0)
            ms = (np.where(w)[0] + z*PER_ZONE).tolist(); tamper_meters |= set(ms)
            alerts.append(dict(t=int(t), type=T_TAMPER, severity="High", meters=ms, zone=z,
                reason=f"{len(ms)} meters in Zone {z+1} report near zero while zone supply stays normal (gap {gap8[t+4, z]:.0%})."))

    # 2) under-reporting vs drift: sustained low usage against the verified baseline
    low = r96 < 0.8; sus = np.zeros_like(low); c = np.zeros(N_METERS, int)
    for t in range(T):
        c = np.where(low[t], c + 1, 0); sus[t] = c >= 4
    groups = {T_THEFT: [], T_DRIFT: []}
    for m in range(N_METERS):
        if m in tamper_meters: continue
        ts = np.where(sus[TRAIN_STEPS:, m])[0]
        if len(ts):
            t0 = ts[0] + TRAIN_STEPS
            rec = R[t0-48:t0+1, m].sum() / (E[t0-48:t0+1, m].sum() + 1)
            pri = R[t0-144:t0-48, m].sum() / (E[t0-144:t0-48, m].sum() + 1)
            drop = pri - rec          # sudden step = big gap, slow creep = small gap
            groups[T_THEFT if drop > 0.32 else T_DRIFT].append((t0, m))
    for typ, items in groups.items():
        if items:
            t = min(i[0] for i in items); ms = sorted(i[1] for i in items)
            lvl = 1 - np.mean([r96[t, m] for m in ms])
            reason = (f"{', '.join(meter_name(m) for m in ms)} read about {lvl:.0%} below their verified normal, in one step. Zone supply gap grows." if typ == T_THEFT else
                      f"{', '.join(meter_name(m) for m in ms)} creeping down about {lvl:.0%} vs verified baseline. A model that retrains on recent data would learn this as normal.")
            alerts.append(dict(t=int(t), type=typ, severity="High" if typ == T_THEFT else "Medium", meters=ms, zone=None, reason=reason))

    # 3) leak: steady night flow with a pressure dip
    pad = np.pad(R, ((7, 0), (0, 0)), constant_values=1e9)
    min8 = sliding_window_view(pad, 8, axis=0).min(-1)
    pbase = P[:TRAIN_STEPS][(hrs[:TRAIN_STEPS] < 5)].mean(0)
    leak = (hrs < 5)[:, None] & (min8 > 0.8) & live[:, None]
    ms = [m for m in range(N_METERS) if leak[:, m].any()]
    if ms:
        t = min(int(np.where(leak[:, m])[0][0]) for m in ms)
        dip = np.mean([pbase[m] - P[t-3:t+1, m].mean() for m in ms])
        alerts.append(dict(t=t, type=T_LEAK, severity="Medium", meters=ms, zone=None,
            reason=f"{', '.join(meter_name(m) for m in ms)} shows steady night flow and pressure about {dip:.1f} bar below normal."))

    # 4) bypass attempts: unsigned or replayed messages, rejected before reaching the database
    rj = d["rejected"]
    if len(rj):
        nb, nr = (rj.kind == "bad signature").sum(), (rj.kind == "replayed sequence").sum()
        alerts.append(dict(t=int(rj.t.min()), type=T_BYPASS, severity="High", meters=sorted(rj.meter.unique().tolist()), zone=None,
            reason=f"{len(rj)} messages rejected: {nb} bad signature, {nr} replayed sequence. None reached the database."))

    # ML layer: Isolation Forest trained on the verified baseline days
    ph = np.array([P[:TRAIN_STEPS][hrs[:TRAIN_STEPS] == h].mean() for h in range(24)])
    pdev = P - ph[hrs][:, None]
    gz = np.repeat(gap8, PER_ZONE, axis=1)
    X = np.stack([r8, r96, pdev, gz], -1).reshape(-1, 4)
    sel = np.zeros((T, N_METERS), bool); sel[96:TRAIN_STEPS] = True
    iso = IsolationForest(n_estimators=100, contamination=0.01, random_state=0).fit(X[sel.ravel()])
    ml = (-iso.score_samples(X)).reshape(T, N_METERS)
    for a in alerts: a["onset"] = min(_onset(a, R, E), a["t"])
    alerts.sort(key=lambda a: a["t"])
    return dict(alerts=alerts, E=E, ratio96=r96, gap8=gap8, ml=ml)

def evaluate(d, det):
    tr, al = d["truth"], det["alerts"]
    if tr is None:
        return dict(detected="n/a", hours=None, false_alarms=len(al))
    match = [a for a in al if a["type"] == tr["type"] and a["t"] >= tr["start"]
             and (tr["type"] == T_BYPASS or set(a["meters"]) & set(tr["meters"]))]
    return dict(detected="Yes" if match else "No",
                hours=(min(a["t"] for a in match) - tr["start"]) * 0.25 if match else None,
                false_alarms=len(al) - len(match))
