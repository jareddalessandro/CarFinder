"""auto.dev Vehicle Listings API (https://docs.auto.dev/v2/products/vehicle-listings)."""
import calendar
import logging
import re
from datetime import date

from . import analyze, net
from .models import Listing

log = logging.getLogger(__name__)

API_URL = "https://api.auto.dev/listings"
PROVIDER = "autodev"
MAX_PAGE_NUMBER = 50   # past page 50 the API switches to opaque cursors


class BudgetExhausted(Exception):
    pass


class AutoDevError(Exception):
    pass


def daily_allowance(db, monthly_budget, today: date):
    """Spread the remaining monthly budget evenly over the remaining days."""
    month_start = today.replace(day=1).isoformat()
    used = db.calls_since(PROVIDER, month_start)
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    days_left = days_in_month - today.day + 1
    remaining = max(0, monthly_budget - used)
    return remaining // days_left if days_left else remaining, used


def build_params(search, cfg):
    years = sorted(int(y) for y in search["years"])
    params = {
        "vehicle.make": search["make"],
        "vehicle.model": search["model"],
        "vehicle.year": str(years[0]) if years[0] == years[-1] else f"{years[0]}-{years[-1]}",
        "zip": cfg["location"]["zip"],
        "distance": int(cfg["location"]["radius_miles"]),
        "limit": int(cfg["autodev"]["page_size"]),
        "sort": cfg["autodev"]["sort"],
    }
    f = cfg["filters"]
    # auto.dev's vehicle.fuel says "Gasoline" even for these hybrids, so hybrid
    # filtering is done by series instead (see choose_series).
    if f["awd_only"] and cfg["autodev"]["server_side_filters"]:
        params["vehicle.drivetrain"] = "AWD"
    conditions = {c.lower() for c in f["conditions"]}
    if conditions == {"new"}:
        params["retailListing.used"] = "false"
    elif "new" not in conditions:
        params["retailListing.used"] = "true"
        if conditions == {"cpo"}:
            params["retailListing.cpo"] = "true"
    if f["max_price"]:
        params["retailListing.price"] = f"1-{int(f['max_price'])}"
    return params


FACET_LABEL = re.compile(r"^(.*) \((\d+)\)$")


def is_hybrid_series(series):
    s = series.lower()
    return "hybrid" in s and "plug-in" not in s


def series_trim(series):
    """'Hybrid SEL 4dr SUV AWD w/8 ... (2.5L ...)' -> 'Hybrid SEL'."""
    return re.split(r"\s\d+dr\b|\s\(", series, maxsplit=1)[0]


def choose_series(facet, search, cfg):
    """Pick the series (exact auto.dev strings) worth fetching: hybrids (unless
    the search allows gas), and only the configured trims. Returns [(series, count)]."""
    hybrid_only = analyze.wants_hybrid(search, cfg)
    allowed = analyze.trims_for(search, cfg)
    chosen = []
    for label in facet:
        m = FACET_LABEL.match(label)
        name, count = (m.group(1), int(m.group(2))) if m else (label, 0)
        if hybrid_only and not is_hybrid_series(name):
            continue
        if not analyze.trim_allowed(series_trim(name), allowed):
            continue
        chosen.append((name, count))
    return chosen


class AutoDevClient:
    def __init__(self, session, api_key, db, today: date):
        if not api_key:
            raise AutoDevError("AUTODEV_API_KEY is not set (put it in .env).")
        self.session = session
        self.api_key = api_key
        self.db = db
        self.today = today
        self.usage_remaining = None   # from X-Usage-Remaining, when the API sends it

    def get_page(self, params, page):
        resp = net.request(
            self.session, "GET", API_URL,
            params={**params, "page": page},
            headers={"Authorization": f"Bearer {self.api_key}"},
        )
        self.db.add_calls(PROVIDER, self.today.isoformat())
        remaining = resp.headers.get("X-Usage-Remaining")
        if remaining and remaining.isdigit():
            self.usage_remaining = int(remaining)
        if resp.status_code in (401, 403):
            raise AutoDevError(f"auto.dev rejected the API key (HTTP {resp.status_code}).")
        if resp.status_code == 402:
            raise BudgetExhausted("auto.dev reports the plan quota is used up (HTTP 402).")
        if resp.status_code != 200:
            raise AutoDevError(f"auto.dev HTTP {resp.status_code}: {resp.text[:300]}")
        body = resp.json()
        rows = body.get("data") or []
        links = body.get("links")
        has_next = bool(links.get("next")) if isinstance(links, dict) else bool(rows)
        return rows, has_next, body.get("total")

    def get_facets(self, params):
        resp = net.request(
            self.session, "GET", API_URL,
            params={**params, "limit": 1, "includes": "facets"},
            headers={"Authorization": f"Bearer {self.api_key}"},
        )
        self.db.add_calls(PROVIDER, self.today.isoformat())
        if resp.status_code != 200:
            raise AutoDevError(f"auto.dev facets HTTP {resp.status_code}: {resp.text[:300]}")
        return resp.json().get("facets") or {}


def collect(client, cfg, allowance):
    """Fetch every configured search, cheapest first, round-robin by page so a
    tight budget is shared fairly between models. Returns (rows, stats)."""
    max_pages = min(int(cfg["autodev"]["max_pages_per_search"]), MAX_PAGE_NUMBER)
    state, calls = [], 0
    for search in cfg["searches"]:
        label = f"{search['make']} {search['model']} {'/'.join(map(str, search['years']))}"
        if not analyze.wants_hybrid(search, cfg):
            label += " (gas)"
        s = {"label": label, "params": build_params(search, cfg), "page": 1,
             "done": False, "rows": 0, "total": None, "complete": False, "series": None}
        use_series = cfg["autodev"]["server_side_filters"] and (
            analyze.wants_hybrid(search, cfg) or analyze.trims_for(search, cfg))
        if use_series and calls < allowance:
            # One cheap call to learn the exact series names in the area, then
            # fetch only the (hybrid) series for the wanted trims.
            facet = client.get_facets(s["params"]).get("series")
            calls += 1
            if facet:
                chosen = choose_series(facet, search, cfg)
                s["series"] = [name for name, _ in chosen]
                # (Facet counts are not reliable, so they aren't logged.)
                log.info("%s: %d matching series: %s", label, len(chosen),
                         "; ".join(series_trim(n) for n, _ in chosen))
                if chosen:
                    s["params"]["vehicle.series"] = ",".join(s["series"])
                else:
                    s["done"] = s["complete"] = True
            else:
                log.warning("%s: auto.dev returned no series facet; fetching unfiltered.", label)
        state.append(s)

    rows, budget_hit = [], False
    while not all(s["done"] for s in state):
        for s in state:
            if s["done"]:
                continue
            if calls >= allowance or client.usage_remaining == 0:
                budget_hit = True
                break
            params = dict(s["params"])
            if s["page"] == 1:
                params["includes"] = "total"
            try:
                page_rows, has_next, total = client.get_page(params, s["page"])
            except BudgetExhausted as e:
                log.warning("%s", e)
                budget_hit = True
                break
            calls += 1
            if total is not None:
                s["total"] = total
            for r in page_rows:
                r["_search"] = s["label"]
            rows.extend(page_rows)
            s["rows"] += len(page_rows)
            log.info("auto.dev %s page %d: %d listings", s["label"], s["page"], len(page_rows))
            if not page_rows or not has_next:
                s["done"] = s["complete"] = True
            elif s["page"] >= max_pages:
                s["done"] = True
            s["page"] += 1
        if budget_hit:
            break

    stats = {
        "calls": calls,
        "allowance": allowance,
        "budget_hit": budget_hit,
        "searches": [{k: s[k] for k in ("label", "rows", "total", "complete", "series")}
                     for s in state],
    }
    return rows, stats


def _first(*values):
    for v in values:
        if v not in (None, ""):
            return v
    return None


def _int(v):
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return None


def normalize(row):
    """Map one auto.dev listing to a Listing. Tolerates missing/renamed fields."""
    v = row.get("vehicle") or {}
    r = row.get("retailListing") or {}
    vin = (_first(row.get("vin"), v.get("vin")) or "").upper()
    if len(vin) != 17:
        return None
    loc = row.get("location")
    lon = lat = None
    if isinstance(loc, (list, tuple)) and len(loc) == 2:
        lon, lat = loc   # GeoJSON order
    price = _int(r.get("price"))
    history = row.get("history") if isinstance(row.get("history"), dict) else {}
    accidents = _int(history.get("accidentCount"))
    if accidents is None and isinstance(history.get("accidents"), bool):
        accidents = int(history["accidents"])
    # vehicle.fuel is unreliable ("Gasoline" for hybrids); the series string
    # comes from a decoded style and names the powertrain.
    series = v.get("series") or ""
    if series:
        fuel_hint = "Hybrid" if is_hybrid_series(series) else (
            "Plug-In Hybrid" if "plug-in" in series.lower() else "Gasoline")
    else:
        fuel_hint = "Hybrid" if "hybrid" in (v.get("trim") or "").lower() else ""
    return Listing(
        vin=vin,
        year=_int(v.get("year")),
        make=v.get("make") or "",
        model=v.get("model") or "",
        trim=v.get("trim") or "",
        price=price if price else None,
        miles=_int(_first(r.get("miles"), r.get("mileage"), v.get("miles"), v.get("mileage"))),
        used=bool(r.get("used")),
        cpo=bool(r.get("cpo")),
        dealer=r.get("dealer") or "",
        city=r.get("city") or "",
        state=r.get("state") or "",
        zip=str(r.get("zip") or ""),
        lat=lat,
        lon=lon,
        url=r.get("vdp") or "",
        photo=r.get("primaryImage") or "",
        carfax=r.get("carfaxUrl") or "",
        accidents=accidents,
        owners=_int(history.get("ownerCount")),
        listed_at=_first(r.get("createdAt"), row.get("createdAt")),
        listing_drive=v.get("drivetrain") or "",
        listing_fuel=fuel_hint,
        msrp=_int(v.get("baseMsrp")) or None,
        series=series,
    )
