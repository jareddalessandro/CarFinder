"""Filtering, comparable pricing, history tracking and deal scoring."""
import re
import statistics
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import date, datetime

from . import geo

TRIM_NOISE = re.compile(
    r"\b(hybrid|awd|fwd|htrac|[78][- ]?passenger|sport utility|4d|suv)\b", re.I)
# Kia puts the package before the trim on some years ("X-Line SX", 2027) and
# after it on others ("SX X-Line", 2025); trim_key puts it first either way.
PACKAGES = ("x-line", "x-pro")


def trim_key(trim):
    t = TRIM_NOISE.sub(" ", (trim or "").lower())
    words = [w.strip("-") for w in re.sub(r"[^a-z0-9-]+", " ", t).split()]
    words = [w for w in words if w]
    return " ".join(sorted(words, key=lambda w: w not in PACKAGES))


def trim_allowed(trim, allowed):
    """Every word of an allowed trim must appear in the listing's trim, so "EX"
    matches "EX X-Line" but "SX" doesn't match "SX-Prestige"."""
    if not allowed:
        return True
    have = set(trim_key(trim).split())
    return any(set(trim_key(t).split()) <= have for t in allowed)


def search_for(cfg, make, model, year):
    """The configured search a car belongs to (by make, model and year)."""
    for s in cfg["searches"]:
        if (s["make"].lower() == (make or "").lower() and s["model"].lower() == (model or "").lower()
                and year in {int(y) for y in s["years"]}):
            return s
    return None


def wants_hybrid(search, cfg):
    """A search can override filters.hybrid_only (e.g. a gas-only model year)."""
    return bool(search.get("hybrid_only", cfg["filters"]["hybrid_only"]))


def search_label(search, cfg):
    """'2026/2027 Hyundai Palisade Hybrid', '2025 Kia Telluride (gas)'."""
    return (f"{'/'.join(map(str, search['years']))} {search['make']} {search['model']}"
            + (" Hybrid" if wants_hybrid(search, cfg) else " (gas)"))


def trims_for(search, cfg):
    """A search's own `trims` list, else filters.trims for its model."""
    if search.get("trims"):
        return search["trims"]
    trims_cfg = cfg["filters"]["trims"] or {}
    return trims_cfg.get(search["model"]) or next(
        (v for k, v in trims_cfg.items() if k.lower() == search["model"].lower()), None)


def apply_filters(listings, cfg, origin):
    """Return (kept, reject_counts). Also fills in distance."""
    f = cfg["filters"]
    conditions = {c.lower() for c in f["conditions"]}
    radius = cfg["location"]["radius_miles"]
    kept, rejects = [], Counter()

    for l in listings:
        if origin and l.lat is not None and l.lon is not None:
            l.distance = round(geo.miles_between(origin, (l.lat, l.lon)))

        search = search_for(cfg, l.make, l.model, l.year)
        hybrid_only = search is not None and wants_hybrid(search, cfg)
        if search is None:
            rejects["wrong make/model/year"] += 1
        elif l.price is None:
            rejects["no price"] += 1
        elif l.price < 10000 or (l.msrp and l.price < l.msrp * 0.5):
            rejects["placeholder price (e.g. $37)"] += 1
        elif f["exclude_accidents"] and l.condition != "new" and l.accidents:
            rejects["accident reported"] += 1
        elif f["require_history"] and l.condition != "new" and l.accidents is None:
            rejects["no vehicle history"] += 1
        elif hybrid_only and l.is_hybrid is False:
            rejects["not hybrid"] += 1
        elif hybrid_only and l.is_hybrid is None and not f["include_unverified"]:
            rejects["hybrid unverified"] += 1
        elif f["awd_only"] and l.is_awd is False:
            rejects["not AWD"] += 1
        elif f["awd_only"] and l.is_awd is None and not f["include_unverified"]:
            rejects["AWD unverified"] += 1
        elif l.condition not in conditions and not (l.condition == "cpo" and "used" in conditions):
            rejects["condition"] += 1
        elif f["max_price"] and l.price > f["max_price"]:
            rejects["over max price"] += 1
        elif (f["max_used_miles"] and l.condition != "new" and l.miles
              and l.miles > f["max_used_miles"]):
            rejects["too many miles"] += 1
        elif l.distance is not None and l.distance > radius * 1.1:
            rejects["outside radius"] += 1
        elif not trim_allowed(l.trim, trims_for(search, cfg)):
            rejects["trim not wanted"] += 1
        else:
            if not hybrid_only:   # powertrain doesn't matter for this search
                l.notes = [n for n in l.notes if not n.startswith("Hybrid")]
            l.search = search_label(search, cfg)
            if l.condition != "new" and l.accidents is None:
                l.notes.append("History not confirmed: no accident data in the listing, check the Carfax")
            kept.append(l)
    return kept, rejects


def _days_since(iso, today):
    if not iso:
        return None
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00")).date()
    except ValueError:
        return None
    return max(0, (today - d).days)


def market_median(market, l, cond):
    """The whole-market median for a listing's group (see market.py), if known."""
    if not market:
        return None
    key = "|".join((l.make.lower(), l.model.lower(), str(l.year), cond, trim_key(l.trim)))
    return (market.get("groups") or {}).get(key)


def analyze(listings, db, cfg, today: date, market=None):
    """Score listings against comparables and record them in history. Medians
    come from `market` (every listing in the radius, see market.py) when it has
    the group, else from the listings fetched today.

    Returns a list of dicts (listing fields + analysis), best deals first."""
    min_comps = cfg["scoring"]["min_comparables"]
    drop_alert = cfg["scoring"]["price_drop_alert_dollars"]
    day = today.isoformat()

    def cond_bucket(l):
        return "new" if l.condition == "new" else "used"

    by_trim, by_model = defaultdict(list), defaultdict(list)
    for l in listings:
        base = (l.make, l.model, l.year, cond_bucket(l))
        by_trim[base + (trim_key(l.trim),)].append(l.price)
        by_model[base].append(l.price)

    results = []
    for l in listings:
        base = (l.make, l.model, l.year, cond_bucket(l))
        trim_prices = by_trim[base + (trim_key(l.trim),)]
        whole = market_median(market, l, cond_bucket(l))
        if whole and whole["count"] >= min_comps:
            median, comp_count, comp_basis = whole["median"], whole["count"], "same trim, whole market"
        elif len(trim_prices) >= min_comps:
            median, comp_count, comp_basis = statistics.median(trim_prices), len(trim_prices), "same trim"
        elif len(by_model[base]) >= min_comps:
            median, comp_count, comp_basis = statistics.median(by_model[base]), len(by_model[base]), "all trims"
        else:
            median, comp_count, comp_basis = None, 0, None
        pct_below = round((median - l.price) / median * 100, 1) if median else None

        prev = db.get_listing(l.vin)
        is_new = prev is None or prev["first_seen"] == day
        prev_price = None
        if prev is not None:
            history = [p for d, p in db.price_history(l.vin) if d < day]
            prev_price = history[-1] if history else None
        first_price = prev["first_price"] if prev is not None and prev["first_price"] else l.price
        drop = (prev_price - l.price) if prev_price else 0
        total_drop = (first_price - l.price) if first_price else 0
        first_seen = prev["first_seen"] if prev is not None else day
        days_listed = _days_since(l.listed_at, today)
        if days_listed is None:
            days_listed = _days_since(first_seen, today)

        reasons = []
        score = 0.0
        if pct_below is not None:
            score += max(-30.0, min(30.0, pct_below))
            if pct_below >= 3:
                reasons.append(f"{pct_below:.1f}% below {comp_basis} median")
        if days_listed and days_listed >= 45:
            score += min(days_listed, 120) / 30
            reasons.append(f"listed {days_listed} days (more room to negotiate)")
        if total_drop >= drop_alert:
            score += min(5.0, total_drop / max(first_price, 1) * 100)
            reasons.append(f"down ${total_drop:,} since first seen")
        msrp_pct = round((l.msrp - l.price) / l.msrp * 100, 1) if l.msrp else None
        if l.condition == "new" and msrp_pct is not None and msrp_pct >= 2:
            reasons.append(f"{msrp_pct:.1f}% under base MSRP")
        if l.condition != "new" and l.miles is not None and l.miles < 5000:
            reasons.append("under 5k miles")
        if l.condition != "new" and pct_below is not None and pct_below >= 20:
            # Far under market is the classic sign of a branded (rebuilt/salvage)
            # title, which the listing data can't show.
            l.notes.append(f"Price is {pct_below:.0f}% under market; confirm a clean title before going")
        if any("unclear" in n for n in l.notes):
            # Listing and VIN disagree: a suspiciously low price is often a
            # mislabeled gas or FWD model, so don't let it top the list.
            score -= 10
            reasons.append("ranked lower until hybrid/AWD is confirmed")

        db.upsert_listing(l.vin, day, l.price, asdict(l))
        results.append({
            **asdict(l),
            "title": l.title,
            "condition": l.condition,
            "median": median,
            "comp_count": comp_count,
            "comp_basis": comp_basis,
            "pct_below": pct_below,
            "msrp_pct": msrp_pct,
            "is_new": is_new,
            "prev_price": prev_price,
            "price_drop": drop if drop >= drop_alert else 0,
            "price_rise": -drop if drop < 0 else 0,
            "total_drop": total_drop,
            "first_seen": first_seen,
            "days_listed": days_listed,
            "score": round(score, 2),
            "reasons": reasons,
        })
    db.commit()
    results.sort(key=lambda r: (-r["score"], r["price"]))
    return results


def year_comparison(results, market=None):
    """Median new-car price by model/trim/year, to compare e.g. 2026 vs 2027.
    Uses the whole-market median when known (today's fetch skips cars over max_price)."""
    groups = defaultdict(lambda: defaultdict(list))
    for r in results:
        if r["condition"] != "new":
            continue
        groups[(r["make"], r["model"], trim_key(r["trim"]) or "(unknown trim)")][r["year"]].append(r)
    rows = []
    for (make, model, trim), years in sorted(groups.items()):
        if len(years) < 2:
            continue
        cells = {}
        for y, rs in sorted(years.items()):
            p = [r["price"] for r in rs]
            whole = (market or {}).get("groups", {}).get(
                "|".join((make.lower(), model.lower(), str(y), "new", trim)))
            cells[y] = {"median": whole["median"] if whole else statistics.median(p),
                        "min": min(p), "count": len(p),
                        "gas": not any(r["is_hybrid"] for r in rs)}
        rows.append({"make": make, "model": model, "trim": trim, "years": cells})
    return rows
