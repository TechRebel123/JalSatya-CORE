"""Receives readings from the ESP32 (USB serial), checks the signature and sequence number,
and writes accepted readings to live/valid.csv and refused ones to live/rejected.csv.

Run with the real device over Wi-Fi: python live_bridge.py --http        (ESP32 sends to port 8000)
Run with the real device over USB:     python live_bridge.py --port COM5          (Windows)
                               python live_bridge.py --port /dev/ttyUSB0  (Linux/Mac: check with `ls /dev/tty*`)
Run without hardware (test):   python live_bridge.py --simulate
Attack demo (second terminal): python attack.py tamper | replay | forge
"""
import argparse, csv, hashlib, hmac, json, os, queue, random, socket, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__)); LIVE = os.path.join(HERE, "live")
VALID, REJ, INBOX = (os.path.join(LIVE, n) for n in ("valid.csv", "rejected.csv", "inbox.jsonl"))
KEYS = {"LIVE-01": b"jalsatya-demo-key-change-me"}      # same secret as the firmware. Real design: key lives in a secure chip.
VALID_COLS = ["received", "meter_id", "seq", "ts", "flow_lpm", "total_l", "sig"]

def body(m): return f"{m['meter_id']}|{int(m['seq'])}|{int(m['ts'])}|{float(m['flow_lpm']):.2f}|{float(m['total_l']):.2f}"
def sign(m, key): return hmac.new(key, body(m).encode(), hashlib.sha256).hexdigest()

class Gate:
    """The security gate: nothing reaches the records unless it passes all three checks."""
    def __init__(self): self.last = {}
    def check(self, line):
        try:
            m = json.loads(line); [m[k] for k in VALID_COLS[1:]]
        except Exception:
            return None, "malformed message"
        key = KEYS.get(m["meter_id"])
        if key is None: return m, "unknown meter"
        try: good = hmac.compare_digest(sign(m, key), str(m["sig"]))
        except Exception: return m, "malformed message"
        if not good: return m, "bad signature"
        if int(m["seq"]) <= self.last.get(m["meter_id"], -1): return m, "replayed sequence"
        self.last[m["meter_id"]] = int(m["seq"]); return m, None

def append(path, header, row):
    new = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new: w.writerow(header)
        w.writerow(row)

def handle(gate, line):
    line = line.strip()
    if not line.startswith("{"): return
    now = time.strftime("%Y-%m-%d %H:%M:%S"); m, why = gate.check(line)
    if why is None:
        append(VALID, VALID_COLS, [now] + [m[k] for k in VALID_COLS[1:]])
        print(f"{now}  accepted  flow={float(m['flow_lpm']):.2f} L/min  total={float(m['total_l']):.2f} L")
    else:
        append(REJ, ["received", "reason", "raw"], [now, why, line[:200]])
        print(f"{now}  REJECTED  {why}")

def simulated_device():
    """Stands in for the ESP32: a short 'tap' every 20 seconds."""
    seq, total, t0 = 0, 0.0, time.time()
    while True:
        time.sleep(2); seq += 1; phase = (time.time() - t0) % 20
        flow = max(0.0, random.gauss(6.0, 0.4)) if phase < 8 else 0.0
        total += flow * 2 / 60
        m = dict(meter_id="LIVE-01", seq=seq, ts=int(time.time() - t0), flow_lpm=round(flow, 2), total_l=round(total, 2))
        m["sig"] = sign(m, KEYS["LIVE-01"]); yield json.dumps(m)

def laptop_ips():
    ips = set()
    try: ips |= set(socket.gethostbyname_ex(socket.gethostname())[2])
    except Exception: pass
    try:
        u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.connect(("10.255.255.255", 1)); ips.add(u.getsockname()[0]); u.close()
    except Exception: pass
    return sorted(i for i in ips if not i.startswith("127."))

def start_http(q, port):
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0)); q.put(self.rfile.read(n).decode(errors="ignore"))
            self.send_response(200); self.end_headers(); self.wfile.write(b"ok")
        def do_GET(self):
            self.send_response(200); self.end_headers(); self.wfile.write(b"JalSatya bridge is running")
        def log_message(self, *a): pass
    srv = ThreadingHTTPServer(("0.0.0.0", port), H); threading.Thread(target=srv.serve_forever, daemon=True).start()

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--port"); ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--simulate", action="store_true"); ap.add_argument("--http", action="store_true", help="receive from the ESP32 over Wi-Fi")
    ap.add_argument("--http-port", type=int, default=8000); ap.add_argument("--keep", action="store_true", help="keep old live data")
    a = ap.parse_args(); os.makedirs(LIVE, exist_ok=True)
    if not a.keep:
        for p in (VALID, REJ, INBOX):
            if os.path.exists(p): os.remove(p)
    gate, pos = Gate(), 0
    def inbox():
        nonlocal pos
        if not os.path.exists(INBOX): return []
        with open(INBOX) as f: f.seek(pos); lines = f.readlines(); pos = f.tell()
        return lines
    if a.http:
        q = queue.Queue(); start_http(q, a.http_port)
        print(f"Listening for the ESP32 on port {a.http_port}. Laptop IP(s) to put in the firmware: {', '.join(laptop_ips()) or 'unknown, run ipconfig'}")
        print("Press Ctrl+C to stop.")
        while True:
            while not q.empty(): handle(gate, q.get())
            for l in inbox(): handle(gate, l)
            time.sleep(0.2)
    elif a.simulate:
        print("Simulating a device. Press Ctrl+C to stop.")
        src = simulated_device()
        q = queue.Queue()
        threading.Thread(target=lambda: [q.put(l) for l in src], daemon=True).start()
        while True:
            while not q.empty(): handle(gate, q.get())
            for l in inbox(): handle(gate, l)
            time.sleep(0.2)
    else:
        if not a.port: raise SystemExit("Use --http (Wi-Fi), --port COM5 (USB) or --simulate")
        import serial
        with serial.Serial(a.port, a.baud, timeout=0.3) as s:
            print(f"Listening on {a.port}. Press Ctrl+C to stop.")
            while True:
                raw = s.readline().decode(errors="ignore")
                if raw: handle(gate, raw)
                for l in inbox(): handle(gate, l)

if __name__ == "__main__": main()
