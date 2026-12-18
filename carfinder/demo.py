"""Offline demo: fake auto.dev / NHTSA / OpenAI responses so the whole pipeline
can be tried (and tested) with no API keys. Runs "yesterday" then "today" so
the report shows new listings and price drops."""
import copy
import random
import shutil
from datetime import date, timedelta
from pathlib import Path

from .config import DEFAULTS, ROOT, _merge
from . import main as main_mod

VIN_CHARS = "ABCDEFGHJKLMNPRSTUVWXYZ0123456789"

# (make, model, year, trim, base price) - illustrative numbers only. Trim
# naming mirrors auto.dev: Palisade hybrids say "Hybrid ...", Tellurides don't.
TRIMS = [
    ("Hyundai", "Palisade", 2026, "Hybrid SEL Premium", 48900),
    ("Hyundai", "Palisade", 2026, "Hybrid Limited", 53400),
    ("Hyundai", "Palisade", 2026, "Hybrid Calligraphy", 57300),
    ("Hyundai", "Palisade", 2027, "Hybrid SEL Premium", 49900),
    ("Hyundai", "Palisade", 2027, "Hybrid Limited", 54600),
    ("Hyundai", "Palisade", 2027, "Hybrid Calligraphy", 58500),
    ("Kia", "Telluride", 2027, "EX", 47200),
    ("Kia", "Telluride", 2027, "X-Line SX", 52100),
    ("Kia", "Telluride", 2027, "SX-Prestige", 56800),
    # Previous generation: gas V6 only, and the package comes after the trim.
    ("Kia", "Telluride", 2025, "EX X-Line", 44300),
    ("Kia", "Telluride", 2025, "SX X-Line", 48100),
]
HYBRID_ENGINE = "(2.5L 4cyl Turbo gas/electric hybrid 6A)"
GAS_ENGINE = {"Palisade": "(3.5L 6cyl 8A)", "Telluride": "(2.5L 4cyl Turbo 8A)"}
GAS_ONLY = {("Telluride", 2025): "(3.8L 6cyl 8A)"}
CITIES = [("Brooklyn", "NY", 40.65, -73.95), ("Paramus", "NJ", 40.94, -74.07),
          ("Huntington", "NY", 40.87, -73.42), ("Stamford", "CT", 41.05, -73.54),
          ("Edison", "NJ", 40.52, -74.41), ("Allentown", "PA", 40.60, -75.49),
          ("Hartford", "CT", 41.76, -72.68), ("Philadelphia", "PA", 39.95, -75.16),
          ("Albany", "NY", 42.65, -73.75), ("Providence", "RI", 41.82, -71.41)]


def demo_config():
    cfg = _merge(DEFAULTS, {
        "location": {"zip": "10001", "radius_miles": 250},
        "searches": [{"make": "Hyundai", "model": "Palisade", "years": [2026, 2027]},
                     {"make": "Kia", "model": "Telluride", "years": [2027]},
                     {"make": "Kia", "model": "Telluride", "years": [2025], "hybrid_only": False}],
        # The sample data is hybrid AWD SUVs, so the demo turns those filters on.
        "filters": {"hybrid_only": True, "awd_only": True, "max_used_miles": 30000, "trims": {}},
        "autodev": {"page_size": 100},
        "report": {"output_dir": str(ROOT / "reports" / "demo")},
        "data_dir": str(ROOT / "data" / "demo"),
    })
    cfg["email"]["enabled"] = False
    return cfg


def _vin(rng, make, hybrid):
    prefix = "KM8R" if make == "Hyundai" else "5XYP"
    body = [rng.choice(VIN_CHARS) for _ in range(13)]
    body[3] = "A" if hybrid else "2"   # VIN position 8 = engine code
    return prefix + "".join(body)


def make_inventory(seed=7, count=90):
    rng = random.Random(seed)
    inv = []
    for _ in range(count):
        make, model, year, trim, base = rng.choice(TRIMS)
        used = rng.random() < 0.25
        cpo = used and rng.random() < 0.5
        city, state, lat, lon = rng.choice(CITIES)
        price = base + rng.randint(-3500, 2500) - (rng.randint(2500, 7000) if used else 0)
        kind = rng.random()
        # Most are clean hybrid AWD; some gas (filtered out by series), some FWD
        # (filtered by drivetrain), a few whose VIN disagrees with the listing.
        listed_hybrid, truth_hybrid, truth_awd, listed_drive = True, True, True, "AWD"
        if kind < 0.2:
            listed_hybrid = truth_hybrid = False
            price += 2000
        elif kind < 0.32:
            truth_awd, listed_drive = False, "FWD"
        elif kind < 0.36:
            truth_awd = False          # listing says AWD, VIN says FWD
        elif kind < 0.39:
            truth_hybrid = False       # listing says hybrid, VIN says gas
        if (model, year) in GAS_ONLY:
            listed_hybrid = truth_hybrid = False
        shown_trim = trim if listed_hybrid else trim.replace("Hybrid ", "")
        engine = (HYBRID_ENGINE if listed_hybrid else
                  GAS_ONLY.get((model, year)) or GAS_ENGINE[model])
        vin = _vin(rng, make, truth_hybrid)
        # Like auto.dev: most used cars carry a history summary, new cars don't.
        history = None
        if used and rng.random() < 0.85:
            crashed = rng.random() < 0.25
            history = {"accidentCount": int(crashed), "accidents": crashed,
                       "ownerCount": rng.choice([1, 1, 2]), "usageType": "Personal Use"}
            if crashed:
                price -= 6000   # accident cars sell cheap, as in real data
        inv.append({
            "vin": vin,
            "location": [lon + rng.uniform(-0.2, 0.2), lat + rng.uniform(-0.2, 0.2)],
            "vehicle": {"vin": vin, "year": year, "make": make, "model": model, "trim": shown_trim,
                        "drivetrain": listed_drive, "fuel": "Gasoline",   # auto.dev says Gasoline for all
                        "series": f"{shown_trim} 4dr SUV {listed_drive} {engine}",
                        "baseMsrp": base + 1500},
            "retailListing": {
                "vdp": f"https://example.com/demo/{vin}", "price": round(price, -1),
                "miles": rng.randint(800, 28000) if used else rng.randint(1, 15),
                "used": used, "cpo": cpo, "dealer": f"Demo {make} of {city}", "city": city,
                "state": state, "zip": "00000", "primaryImage": "", "photoCount": 0,
                "createdAt": (date.today() - timedelta(days=rng.randint(1, 120))).isoformat(),
            },
            "history": history,
            "_truth": {"hybrid": truth_hybrid, "awd": truth_awd},
        })
    return inv


class FakeResponse:
    def __init__(self, data, status=200, headers=None):
        self._data, self.status_code, self.headers = data, status, headers or {}
        self.text = str(data)

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    """Routes the URLs CarFinder calls to canned data."""
    FREE_PLAN_PAGE_CAP = 20

    def __init__(self, inventory):
        self.inventory = inventory
        self.by_vin = {x["vin"]: x for x in inventory}
        self.calls = []

    def request(self, method, url, params=None, data=None, json=None, headers=None, timeout=None):
        self.calls.append(url)
        if "api.auto.dev/listings" in url:
            return self._listings(params or {})
        if "vpic.nhtsa.dot.gov" in url:
            return self._vpic(data["data"].split(";"))
        if "zippopotam.us" in url:
            return FakeResponse({"places": [{"latitude": "40.7506", "longitude": "-73.9972"}]})
        if "api.openai.com" in url:
            return FakeResponse(_fake_scout_body())
        raise AssertionError(f"unexpected URL in demo: {url}")

    def _listings(self, p):
        years = p["vehicle.year"].split("-")
        lo, hi = int(years[0]), int(years[-1])
        series = set(p["vehicle.series"].split(",")) if "vehicle.series" in p else None
        max_price = int(p["retailListing.price"].split("-")[1]) if "retailListing.price" in p else None
        rows = [x for x in self.inventory
                if x["vehicle"]["make"] == p["vehicle.make"] and x["vehicle"]["model"] == p["vehicle.model"]
                and lo <= x["vehicle"]["year"] <= hi
                and ("vehicle.fuel" not in p or x["vehicle"]["fuel"] == p["vehicle.fuel"])
                and ("vehicle.drivetrain" not in p or x["vehicle"]["drivetrain"] == p["vehicle.drivetrain"])
                and (series is None or x["vehicle"]["series"] in series)
                and ("retailListing.used" not in p
                     or x["retailListing"]["used"] == (p["retailListing.used"] == "true"))
                and (max_price is None or x["retailListing"]["price"] <= max_price)]
        rows.sort(key=lambda x: x["retailListing"]["price"])
        if "facets" in p.get("includes", ""):
            counts = {}
            for x in rows:
                counts[x["vehicle"]["series"]] = counts.get(x["vehicle"]["series"], 0) + 1
            return FakeResponse({"data": rows[:1], "facets": {
                "series": {f"{k} ({v})": "https://api.auto.dev/listings?..." for k, v in counts.items()}}})
        limit = min(int(p.get("limit", 100)), self.FREE_PLAN_PAGE_CAP)
        page = int(p.get("page", 1))
        chunk = rows[(page - 1) * limit: page * limit]
        has_next = page * limit < len(rows)
        out = [{k: v for k, v in x.items() if k != "_truth"} for x in chunk]
        body = {"data": out, "links": {"self": "x", "next": "y" if has_next else None}}
        if p.get("includes") == "total":
            body["total"] = len(rows)
        return FakeResponse(body)

    def _vpic(self, vins):
        results = []
        for vin in vins:
            t = self.by_vin[vin]["_truth"]
            results.append({
                "VIN": vin, "DriveType": "4WD/4-Wheel Drive/4x4" if t["awd"] else "FWD/Front-Wheel Drive",
                "ElectrificationLevel": "HEV (Hybrid Electric Vehicle) - Level Unknown" if t["hybrid"] else "",
                "FuelTypePrimary": "Gasoline", "FuelTypeSecondary": "Electric" if t["hybrid"] else "",
                "ErrorCode": "0"})
        return FakeResponse({"Results": results})


def _fake_scout_body():
    import json
    payload = {
        "incentives": [
            {"model": "Hyundai Palisade Hybrid", "years": "2026", "type": "cash",
             "summary": "Sample: retail bonus cash on remaining 2026 inventory", "amount": "$1,500",
             "expires": "2026-12-01", "region": "Northeast", "source_url": "https://example.com/demo"},
            {"model": "Kia Telluride Hybrid", "years": "2027", "type": "apr",
             "summary": "Sample: promotional APR for 60 months", "amount": "3.9%",
             "expires": "2026-12-01", "region": "National", "source_url": "https://example.com/demo"}],
        "dealer_deals": [],
        "price_paid": [{"vehicle": "2027 Telluride Hybrid SX", "summary": "Sample: forum users report ~$1k under MSRP",
                        "source_url": "https://example.com/demo"}],
        "notes": [{"summary": "Sample: 2027 Palisade lists ~$1,000 more than 2026 for the same trim.",
                   "source_url": "https://example.com/demo"}],
    }
    return {"model": "demo-model", "usage": {"total_tokens": 0}, "output": [
        {"type": "message", "content": [{"type": "output_text", "text": json.dumps(payload),
                                         "annotations": []}]}]}


def run_demo(cfg):
    for d in (cfg["data_dir"], cfg["report"]["output_dir"]):
        shutil.rmtree(d, ignore_errors=True)
    import os
    os.environ.setdefault("AUTODEV_API_KEY", "demo")
    os.environ.setdefault("OPENAI_API_KEY", "demo")

    today = date.today()
    inv = make_inventory()
    main_mod.run(cfg, today=today - timedelta(days=1), session=FakeSession(inv), demo=True)

    # Next day: some sold, some price cuts, some fresh arrivals.
    rng = random.Random(11)
    inv2 = [copy.deepcopy(x) for x in inv if rng.random() > 0.08]
    for x in inv2:
        if rng.random() < 0.12:
            x["retailListing"]["price"] -= rng.choice([500, 750, 1000, 1500, 2000])
    inv2 += make_inventory(seed=99, count=8)
    return main_mod.run(cfg, today=today, session=FakeSession(inv2), demo=True)
