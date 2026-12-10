"""DEMO login. Fixed demo accounts and a fixed demo OTP: no SMS is sent. A real deployment would use the utility's SMS gateway,
hashed credentials, rate limiting and audited admin actions."""
import hashlib, hmac, os, time
import pandas as pd, streamlit as st

SALT = b"jalsatya-demo-salt"
def _h(p): return hashlib.pbkdf2_hmac("sha256", p.encode(), SALT, 50_000).hex()
ACCOUNTS = {"9999900000": dict(name="Utility admin", role="admin", pw=_h("admin123")),
            "9999911111": dict(name="Demo customer", role="customer", pw=_h("demo123"), meter="LIVE-01")}
DEMO_OTP, OTP_VALID_S, MAX_FAILS, LOCK_S = "123456", 300, 3, 30
AUDIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "live", "audit.csv")

def audit(event, phone, role=""):
    os.makedirs(os.path.dirname(AUDIT), exist_ok=True); new = not os.path.exists(AUDIT)
    with open(AUDIT, "a") as f:
        if new: f.write("time,event,phone,role\n")
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')},{event},{phone[:2]}******{phone[-2:]},{role}\n")

def verify(phone, secret, method, otp_time=None):
    acc = ACCOUNTS.get(phone)
    if acc is None: return None
    if method == "OTP":
        ok = otp_time is not None and time.time() - otp_time < OTP_VALID_S and hmac.compare_digest(secret, DEMO_OTP)
    else: ok = hmac.compare_digest(_h(secret), acc["pw"])
    return acc if ok else None

def login_page():
    ss = st.session_state; now = time.time()
    ss.setdefault("fails", []); ss["fails"] = [x for x in ss["fails"] if now - x < LOCK_S]
    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        st.title("JalSatya")
        st.caption("Smart water meters you can trust · Team SUDO · HELIOS 2026")
        st.warning("Demo login. No SMS is sent and the accounts are built in.")
        with st.expander("Demo accounts"):
            st.write("**Admin:** phone 9999900000 · password admin123\n\n**Customer:** phone 9999911111 · password demo123\n\n**OTP for both:** 123456")
        locked = len(ss["fails"]) >= MAX_FAILS
        if locked: st.error(f"Too many wrong attempts. Try again in {LOCK_S - (now - ss['fails'][0]):.0f} seconds.")
        method = st.radio("Sign in with", ["OTP", "Password"], horizontal=True)
        phone = st.text_input("Phone number", max_chars=10, placeholder="10-digit number")
        if method == "OTP":
            if st.button("Send OTP", disabled=locked):
                ss["otp_time"] = now; audit("otp_sent", phone or "0000000000")
            if ss.get("otp_time"): st.success(f"Demo mode: no SMS is sent. Your OTP is {DEMO_OTP} (valid 5 minutes).")
            secret = st.text_input("OTP", max_chars=6, type="password")
        else:
            secret = st.text_input("Password", type="password")
        if st.button("Log in", type="primary", disabled=locked):
            acc = verify(phone, secret, method, ss.get("otp_time"))
            if acc:
                ss["user"] = dict(acc, phone=phone); audit("login_ok", phone, acc["role"]); st.rerun()
            else:
                ss["fails"].append(now); audit("login_failed", phone or "0000000000"); st.error("Wrong phone number or code. Try again.")

def require_login():
    if st.session_state.get("user"): return st.session_state["user"]
    login_page(); st.stop()

def sidebar_user(user):
    st.write(f"**{user['name']}** · {user['role']}")
    if st.button("Log out"):
        audit("logout", user["phone"], user["role"]); st.session_state.pop("user", None); st.session_state.pop("otp_time", None); st.rerun()

def show_audit():
    try: df = pd.read_csv(AUDIT).tail(8).iloc[::-1]
    except Exception: return
    st.write("**Recent sign-in activity**"); st.dataframe(df, hide_index=True)
