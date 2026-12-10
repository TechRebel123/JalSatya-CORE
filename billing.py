"""Illustrative slab tariff, scaled to the demo data. Not a real utility rate."""
import numpy as np, pandas as pd
from data_gen import *

SLABS = [("First 3 kL", 3.0, 6.0), ("Next 2 kL", 2.0, 10.0), ("Above 5 kL", None, 15.0)]   # (label, size in kL, Rs per kL)
FIXED = 40.0                                                                                # fixed monthly meter charge, Rs
HOLD_TYPES = {T_TAMPER, T_THEFT, T_DRIFT}                                                   # alerts that make the data untrustworthy

def compute_bill(kl):
    left, rows, total = kl, [], 0.0
    for label, size, rate in SLABS:
        used = left if size is None else min(left, size)
        rows.append({"Slab": label, "Usage (kL)": round(used, 3), "Rate (Rs/kL)": rate, "Amount (Rs)": round(used * rate, 2)})
        total += used * rate; left -= used
    return round(total + FIXED, 2), rows

def history_kl(d):
    """Month-to-date usage of the demo customer (simulated history of meter M-001, scaled to 30 days)."""
    return float(d["reported"][:, 0].sum() / (T / STEPS_PER_DAY) * 30 / 1000)

def bills_table(d, det, t, visible, live_kl, live_leak):
    f = 30 / ((t + 1) / STEPS_PER_DAY)
    use = d["reported"][:t+1].sum(0) * f / 1000; exp = det["E"][:t+1].sum(0) * f / 1000
    held = {m for a in visible if a["type"] in HOLD_TYPES for m in a["meters"]}
    leak = {m for a in visible if a["type"] == T_LEAK for m in a["meters"]}
    rows = [dict(Meter="LIVE-01 (ESP32)", Zone="Live", **{"30-day usage (kL)": round(live_kl, 3)},
                 **{"Bill (Rs)": f"{compute_bill(live_kl)[0]:.2f}", "Provisional (Rs)": "", "Status": "Billed, leak warning" if live_leak else "Billed"})]
    for m in range(N_METERS):
        if m in held:
            rows.append(dict(Meter=meter_name(m), Zone=str(m // PER_ZONE + 1), **{"30-day usage (kL)": round(use[m], 2)},
                             **{"Bill (Rs)": "On hold", "Provisional (Rs)": f"{compute_bill(exp[m])[0]:.2f}", "Status": "Data under verification"}))
        else:
            rows.append(dict(Meter=meter_name(m), Zone=str(m // PER_ZONE + 1), **{"30-day usage (kL)": round(use[m], 2)},
                             **{"Bill (Rs)": f"{compute_bill(use[m])[0]:.2f}", "Provisional (Rs)": "", "Status": "Billed, leak alert" if m in leak else "Billed"}))
    return pd.DataFrame(rows), held
