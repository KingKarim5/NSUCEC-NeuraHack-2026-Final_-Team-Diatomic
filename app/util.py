import math
from datetime import datetime, timedelta, timezone

BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
ASCII_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
DHAKA = timezone(timedelta(hours=6))


def parse_ts(s):
    """Parse an ISO-8601 timestamp; must carry a timezone (all pack timestamps are UTC 'Z')."""
    if s is None or not isinstance(s, str) or not s.strip():
        raise ValueError("missing timestamp")
    dt = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("timestamp without timezone")
    return dt.astimezone(timezone.utc)


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


def now_utc():
    return datetime.now(timezone.utc)


def now_iso():
    return iso(now_utc())


def hours_between(a, b):
    return (b - a).total_seconds() / 3600.0


def fmt_dur(hours):
    mins = int(round(hours * 60))
    if mins < 60:
        return f"{mins} min"
    h, m = divmod(mins, 60)
    if h < 48:
        return f"{h}h {m:02d}m"
    return f"{h // 24}d {h % 24}h"


def haversine_m(lat1, lon1, lat2, lon2):
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def clip(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def sat(x):
    """Saturating map [0, inf) -> [0, 1)."""
    return 1.0 - math.exp(-max(0.0, x))


def to_bn_digits(s):
    return str(s).translate(BN_DIGITS)


def point_in_polygon(lat, lon, ring):
    """ring: list of [lon, lat]."""
    inside = False
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        if (y1 > lat) != (y2 > lat):
            xin = (x2 - x1) * (lat - y1) / ((y2 - y1) or 1e-12) + x1
            if lon < xin:
                inside = not inside
    return inside
