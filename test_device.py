"""Pretends to be the ESP32 over Wi-Fi, to test the laptop side before the hardware is ready.
  python test_device.py                 (sends to this laptop)
  python test_device.py 192.168.43.25   (sends to the laptop's hotspot IP, e.g. from another computer)
Stop with Ctrl+C."""
import json, sys, time, urllib.request
from live_bridge import KEYS, sign
ip = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"; seq, total = 0, 0.0
while True:
    seq += 1; flow = 6.0 if seq % 10 < 4 else 0.0; total += flow * 2 / 60
    m = dict(meter_id="LIVE-01", seq=seq, ts=seq * 2, flow_lpm=flow, total_l=round(total, 2)); m["sig"] = sign(m, KEYS["LIVE-01"])
    try: print(urllib.request.urlopen(urllib.request.Request(f"http://{ip}:8000/reading", json.dumps(m).encode()), timeout=3).read().decode())
    except Exception as e: print("cannot reach the bridge:", e)
    time.sleep(2)
