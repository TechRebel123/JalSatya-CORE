"""Synthetic zone geometry for the map. Five zones that tile one area with no gaps.

Change CENTER to move the whole network somewhere else. Coordinates are made up, not real utility zones.
"""
import math
import numpy as np

CENTER = (12.9716, 77.5946)   # (lat, lng) of the middle of the network

# Shared corner points in km from CENTER (x = east, y = north). Zones share edges, so they tile cleanly.
_P = dict(
    T0=(-4.2, 1.25), T1=(0.2, 1.40), T2=(4.3, 1.20),
    M0=(-4.4, 0.00), Ma=(-1.6, 0.15), Mb=(0.2, -0.05), Mc=(2.1, 0.10), M2=(4.5, -0.10),
    B0=(-4.1, -1.30), S1=(-1.5, -1.40), S2=(2.0, -1.35), B3=(4.4, -1.20),
)
_ZONES = [
    ["T0", "T1", "Mb", "Ma", "M0"],      # Zone 1
    ["T1", "T2", "M2", "Mc", "Mb"],      # Zone 2
    ["M0", "Ma", "S1", "B0"],            # Zone 3
    ["Ma", "Mb", "Mc", "S2", "S1"],      # Zone 4
    ["Mc", "M2", "B3", "S2"],            # Zone 5
]

def _to_latlng(x_km, y_km):
    lat0, lng0 = CENTER
    return (lat0 + y_km / 110.574, lng0 + x_km / (111.320 * math.cos(math.radians(lat0))))

def zone_polygons():
    """List of polygons, one per zone, each a list of [lat, lng] points."""
    return [[list(_to_latlng(*_P[k])) for k in zone] for zone in _ZONES]

def zone_centroid(poly):
    """Simple average of the corners. Good enough for placing a label inside these shapes."""
    return [sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly)]


# ---- meters inside zones -------------------------------------------------------------------------

def _poly_km(z):
    return [_P[k] for k in _ZONES[z]]

def _inside(pt, poly):
    x, y = pt; hit = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit

def _edge_dist(pt, poly):
    p = np.array(pt, float); best = 1e9
    for a, b in zip(poly, poly[1:] + poly[:1]):
        a, b = np.array(a, float), np.array(b, float)
        t = np.clip(np.dot(p - a, b - a) / np.dot(b - a, b - a), 0, 1)
        best = min(best, float(np.linalg.norm(p - (a + t * (b - a)))))
    return best

def meter_points(z, n=10, margin=0.15):
    """n well-spread points inside zone z, as [lat, lng], ordered top to bottom then left to right."""
    poly = _poly_km(z); xs, ys = zip(*poly)
    cand = np.array([(x, y) for x in np.arange(min(xs), max(xs), 0.1) for y in np.arange(min(ys), max(ys), 0.1)
                     if _inside((x, y), poly) and _edge_dist((x, y), poly) >= margin])
    chosen = [int(np.argmin(((cand - cand.mean(0)) ** 2).sum(1)))]       # start in the middle, then keep adding
    d = ((cand - cand[chosen[0]]) ** 2).sum(1)                           # the point farthest from those chosen
    while len(chosen) < n:
        i = int(np.argmax(d)); chosen.append(i); d = np.minimum(d, ((cand - cand[i]) ** 2).sum(1))
    pts = cand[chosen]
    order = sorted(range(n), key=lambda i: (-round(pts[i][1] / 0.45), pts[i][0]))
    return [list(_to_latlng(*pts[i])) for i in order]

def zone_label_point(z, offset=0.42):
    """Where the zone name goes: just above the top row of zones, just below the bottom row."""
    xs, ys = zip(*_poly_km(z))
    return list(_to_latlng(sum(xs) / len(xs), max(ys) + offset if z < 2 else min(ys) - offset))
