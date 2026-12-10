"""Synthetic data for the JalSatya prototype: 50 meters, 5 zones, 5 days, one reading per 15 minutes."""
import numpy as np, pandas as pd

N_METERS, N_ZONES, PER_ZONE = 50, 5, 10
STEPS_PER_DAY, DAYS = 96, 5
T = STEPS_PER_DAY * DAYS
TRAIN_STEPS = 2 * STEPS_PER_DAY            # first 2 days = verified baseline
ATTACK_START = 3 * STEPS_PER_DAY + 24      # day 4, 06:00
START_TIME = pd.Timestamp("2026-12-01 00:00")
SCENARIOS = ["Normal", "Tampered data", "Data poisoning", "Encryption bypass", "Leak", "Theft"]

T_TAMPER = "Tampered data"
T_THEFT = "Under-reporting (possible theft)"
T_DRIFT = "Data drift (possible poisoning)"
T_LEAK = "Leak"
T_BYPASS = "Rejected messages (bypass attempt)"

def meter_name(i): return f"M-{i+1:03d}"
def time_of(t): return START_TIME + pd.Timedelta(minutes=15 * int(t))

_PROFILE = np.array([0,0,0,0,0,0.3,1.8,2.6,1.8,1.0,0.8,0.9,1.1,0.9,0.7,0.7,0.9,1.4,2.2,2.4,1.6,0.9,0.3,0.0])

def generate(scenario="Normal", seed=7):
    rng = np.random.default_rng(seed)
    base = rng.uniform(0.8, 1.6, N_METERS)
    hrs = (np.arange(T) % STEPS_PER_DAY) // 4
    prof = _PROFILE[hrs][:, None]
    real = base[None, :] * prof * np.clip(1 + 0.3 * rng.standard_normal((T, N_METERS)), 0, None)
    flush = (prof == 0) & (rng.random((T, N_METERS)) < 0.04)
    real[flush] = 2.0
    pressure = 2.5 - 0.12 * prof + 0.04 * rng.standard_normal((T, N_METERS))
    reported = real.copy()
    truth, rejected = None, pd.DataFrame(columns=["t", "meter", "kind"])

    if scenario == "Tampered data":
        m = list(range(10, 18)); reported[ATTACK_START:, m] = 0
        truth = dict(type=T_TAMPER, meters=m, start=ATTACK_START)
    elif scenario == "Data poisoning":
        m, s = [30, 31, 32], TRAIN_STEPS + 8
        reported[s:, m] *= np.linspace(1, 0.5, T - s)[:, None]
        truth = dict(type=T_DRIFT, meters=m, start=s)
    elif scenario == "Theft":
        m = [4, 5]; reported[ATTACK_START:, m] *= 0.5
        truth = dict(type=T_THEFT, meters=m, start=ATTACK_START)
    elif scenario == "Leak":
        m, s = [16], 3 * STEPS_PER_DAY + 88
        real[s:, 16] += 1.2; reported[s:, 16] = real[s:, 16]; pressure[s:, 16] -= 0.35
        truth = dict(type=T_LEAK, meters=m, start=s)
    elif scenario == "Encryption bypass":
        n = 40
        rejected = pd.DataFrame({"t": np.sort(rng.integers(ATTACK_START, T, n)),
                                 "meter": rng.integers(0, N_METERS, n),
                                 "kind": np.where(np.arange(n) % 2 == 0, "bad signature", "replayed sequence")})
        truth = dict(type=T_BYPASS, meters=sorted(rejected.meter.unique().tolist()), start=ATTACK_START)

    zone_real = real.reshape(T, N_ZONES, PER_ZONE).sum(2)
    supply = zone_real * 1.03 + 0.2 * rng.standard_normal((T, N_ZONES))
    return dict(scenario=scenario, reported=reported, pressure=pressure, supply=supply,
                rejected=rejected, truth=truth)
