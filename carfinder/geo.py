"""ZIP -> coordinates (free zippopotam.us lookup, cached) and distances."""
import logging
import math

from . import net

log = logging.getLogger(__name__)


def zip_coords(session, db, zip_code):
    key = f"zip:{zip_code}"
    cached = db.get_kv(key)
    if cached:
        return tuple(cached)
    try:
        resp = net.request(session, "GET", f"https://api.zippopotam.us/us/{zip_code}", retries=2)
        resp.raise_for_status()
        place = resp.json()["places"][0]
        coords = (float(place["latitude"]), float(place["longitude"]))
    except Exception as e:
        log.warning("Couldn't look up ZIP %s (%s); distances won't be shown.", zip_code, e)
        return None
    db.set_kv(key, coords)
    return coords


def miles_between(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 3958.8 * 2 * math.asin(math.sqrt(h))
