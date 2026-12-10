"""Demo attacks on the live meter. The bridge must be running.
  python attack.py tamper   change the litres in a real message, keep the old signature
  python attack.py replay   send a genuine old message again
  python attack.py forge    pretend to be a meter the system does not know
"""
import csv, json, os, sys
LIVE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "live")
mode = sys.argv[1] if len(sys.argv) > 1 else "tamper"
rows = list(csv.DictReader(open(os.path.join(LIVE, "valid.csv"))))
if not rows: raise SystemExit("No accepted readings yet. Wait for the device first.")
m = {k: rows[-1][k] for k in ("meter_id", "seq", "ts", "flow_lpm", "total_l", "sig")}
if mode == "tamper": m["total_l"] = f"{float(m['total_l']) + 50:.2f}"; m["seq"] = str(int(m["seq"]) + 1)
elif mode == "forge": m.update(meter_id="LIVE-99", sig="0" * 64)
elif mode != "replay": raise SystemExit("mode must be tamper, replay or forge")
with open(os.path.join(LIVE, "inbox.jsonl"), "a") as f: f.write(json.dumps(m) + "\n")
print(f"Sent a {mode} message.")
