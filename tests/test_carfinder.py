from datetime import date, timedelta

import pytest

import statistics

from carfinder import analyze, autodev, demo, market, scout, vindecode
from carfinder.db import DB
from carfinder.main import run
from carfinder.models import Listing


@pytest.mark.parametrize("text,expected", [
    ("AWD", True), ("4WD/4-Wheel Drive/4x4", True), ("All Wheel Drive", True),
    ("FWD", False), ("FWD/Front-Wheel Drive", False), ("4x2", False),
    ("", None), ("FWD/AWD", None),
])
def test_classify_drive(text, expected):
    assert vindecode.classify_drive(text) is expected


@pytest.mark.parametrize("text,expected", [
    ("Hybrid", True), ("HEV (Hybrid Electric Vehicle) - Level Unknown", True),
    ("Plug-In Hybrid", False), ("PHEV (Plug-in Hybrid Electric Vehicle)", False),
    ("Gasoline", False), ("", None),
])
def test_classify_fuel(text, expected):
    assert vindecode.classify_fuel(text) is expected


def _listing(**kw):
    base = dict(vin="KM8RMESA1TU025075", year=2026, make="Hyundai", model="Palisade",
                trim="Calligraphy Hybrid", price=50000, miles=5, used=False, cpo=False,
                listing_drive="AWD", listing_fuel="Hybrid")
    base.update(kw)
    return Listing(**base)


def test_verify_conflict_is_unverified():
    l = _listing(listing_drive="AWD")
    vindecode.verify(l, {"DriveType": "FWD/Front-Wheel Drive",
                         "ElectrificationLevel": "HEV (Hybrid Electric Vehicle)"})
    assert l.is_hybrid is True
    assert l.is_awd is None
    assert any("Drivetrain unclear" in n for n in l.notes)


def test_verify_fills_missing_drive_from_vin():
    l = _listing(listing_drive="")
    vindecode.verify(l, {"DriveType": "4WD/4-Wheel Drive/4x4", "ElectrificationLevel": "HEV"})
    assert l.is_awd is True and not l.notes


def test_trim_allow_list():
    assert analyze.trim_allowed("Hybrid X-Line SX-Prestige", ["SX-Prestige"])
    assert not analyze.trim_allowed("Hybrid EX", ["SX-Prestige"])
    assert analyze.trim_allowed("Limited", None)
    # Package order differs by year: 2027 "X-Line SX", 2025 "SX X-Line".
    assert analyze.trim_allowed("SX X-Line", ["X-Line SX"])
    assert analyze.trim_allowed("EX X-Pro", ["EX"])
    assert not analyze.trim_allowed("SX-Prestige X-Line", ["X-Line SX"])
    assert not analyze.trim_allowed("SX-Prestige", ["SX"])
    assert analyze.trim_key("SX X-Line") == analyze.trim_key("Hybrid X-Line SX") == "x-line sx"


def test_per_search_rules():
    cfg = demo.demo_config()
    cfg["filters"]["trims"] = {"Telluride": ["EX"]}
    s25 = analyze.search_for(cfg, "Kia", "Telluride", 2025)
    s27 = analyze.search_for(cfg, "kia", "telluride", 2027)
    assert s25 is not s27 and analyze.search_for(cfg, "Kia", "Telluride", 2026) is None
    assert not analyze.wants_hybrid(s25, cfg) and analyze.wants_hybrid(s27, cfg)
    assert analyze.trims_for(s25, cfg) == ["EX"]
    s25["trims"] = ["SX"]
    assert analyze.trims_for(s25, cfg) == ["SX"]


def test_build_params():
    cfg = demo.demo_config()
    p = autodev.build_params(cfg["searches"][0], cfg)
    assert p["vehicle.year"] == "2026-2027"
    assert "vehicle.fuel" not in p          # auto.dev's fuel field is unreliable
    assert p["vehicle.drivetrain"] == "AWD"
    assert p["zip"] == "10001" and p["distance"] == 250
    assert "retailListing.used" not in p


# Real series strings seen from auto.dev (Nov 2026).
SERIES_FACET = {
    "SEL Premium 4dr SUV AWD w/8 Passenger Seating (3.5L 6cyl 8A) (265)": "",
    "Hybrid SEL Premium 4dr SUV AWD w/8 Passenger Seating (2.5L 4cyl Turbo gas/electric hybrid 6A) (218)": "",
    "Hybrid SEL 4dr SUV AWD w/8 Passenger Seating (2.5L 4cyl Turbo gas/electric hybrid 6A) (207)": "",
    "Hybrid Calligraphy Black Ink 4dr SUV AWD (2.5L 4cyl Turbo gas/electric hybrid 6A) (7)": "",
    "Hybrid Limited 4dr SUV AWD (2.5L 4cyl Turbo gas/electric hybrid 6A) (1)": "",
    "Calligraphy 4dr SUV AWD (3.5L 6cyl 8A) (99)": "",
}


def test_choose_series_hybrids_and_trims():
    cfg = demo.demo_config()
    search = cfg["searches"][0]
    names = [n for n, _ in autodev.choose_series(SERIES_FACET, search, cfg)]
    assert len(names) == 4 and all("hybrid" in n for n in names)
    gas_ok = dict(search, hybrid_only=False)
    assert len(autodev.choose_series(SERIES_FACET, gas_ok, cfg)) == len(SERIES_FACET)
    cfg["filters"]["trims"] = {"Palisade": ["SEL Premium", "Limited", "Calligraphy"]}
    chosen = autodev.choose_series(SERIES_FACET, search, cfg)
    assert sorted(autodev.series_trim(n) for n, _ in chosen) == [
        "Hybrid Calligraphy Black Ink", "Hybrid Limited", "Hybrid SEL Premium"]
    assert dict((autodev.series_trim(n), c) for n, c in chosen)["Hybrid SEL Premium"] == 218


def test_normalize_uses_series_not_fuel():
    row = {"vin": "5XYPLESAXVG004910", "location": [-110.9, 32.2], "createdAt": "2025-07-25 19:22:09",
           "vehicle": {"year": 2027, "make": "Kia", "model": "Telluride", "trim": "EX", "fuel": "Gasoline",
                       "drivetrain": "AWD", "baseMsrp": 49870,
                       "series": "EX 4dr SUV AWD (2.5L 4cyl Turbo gas/electric hybrid 6A)"},
           "retailListing": {"price": 47990, "miles": 12, "used": False, "cpo": False, "vdp": "u"}}
    l = autodev.normalize(row)
    assert l.listing_fuel == "Hybrid" and l.msrp == 49870 and l.miles == 12
    assert l.lat == 32.2 and l.lon == -110.9
    assert analyze._days_since(l.listed_at, date(2025, 8, 4)) == 10


def test_accident_and_history_filters():
    cfg = demo.demo_config()
    common = dict(is_hybrid=True, is_awd=True, used=True, miles=9000)
    crashed = _listing(vin="A" * 17, accidents=1, owners=3, **common)
    clean = _listing(vin="B" * 17, accidents=0, owners=1, **common)
    unknown = _listing(vin="C" * 17, **common)
    new = _listing(vin="D" * 17, is_hybrid=True, is_awd=True)          # new cars have no history
    kept, rejects = analyze.apply_filters([crashed, clean, unknown, new], cfg, None)
    assert [l.vin[0] for l in kept] == ["B", "C", "D"] and rejects["accident reported"] == 1
    assert any("check the Carfax" in n for n in unknown.notes) and not new.notes
    cfg["filters"]["require_history"] = True
    kept, rejects = analyze.apply_filters([crashed, clean, unknown, new], cfg, None)
    assert [l.vin[0] for l in kept] == ["B", "D"] and rejects["no vehicle history"] == 1
    cfg["filters"]["exclude_accidents"] = False
    assert len(analyze.apply_filters([crashed], cfg, None)[0]) == 1


def test_normalize_history():
    row = {"vin": "5XYP3DGC9SG632294", "vehicle": {"year": 2025, "make": "Kia", "model": "Telluride"},
           "retailListing": {"price": 28440, "used": True},
           "history": {"accidentCount": 1, "accidents": True, "ownerCount": 3}}
    l = autodev.normalize(row)
    assert l.accidents == 1 and l.owners == 3
    row["history"] = None
    assert autodev.normalize(row).accidents is None


def test_daily_allowance_spreads_budget(tmp_path):
    from carfinder.db import DB
    db = DB(tmp_path / "t.db")
    assert autodev.daily_allowance(db, 900, date(2026, 11, 1))[0] == 30
    db.add_calls("autodev", "2026-11-01", 300)
    assert autodev.daily_allowance(db, 900, date(2026, 11, 21))[0] == 60
    db.add_calls("autodev", "2026-11-21", 600)
    assert autodev.daily_allowance(db, 900, date(2026, 11, 22))[0] == 0


def test_drop_leases():
    data = {"incentives": [
        {"type": "lease", "summary": "$499/month for 24 months"},
        {"type": "other", "summary": "Lease offer for 2027 Telluride Hybrid EX"},
        {"type": "apr", "summary": "3.99% APR for 48 months"},
        {"type": "loyalty", "summary": "Owner Loyalty Bonus", "source_url": "https://x/lease-offers"}],
        "notes": [{"summary": "Leasing is popular"}, {"summary": "Supply is thin"}]}
    out = scout.drop_leases(data)
    assert [x["type"] for x in out["incentives"]] == ["apr", "loyalty"]
    assert out["notes"] == [{"summary": "Supply is thin"}]
    assert scout.drop_leases(None) is None


def test_market_median_matches_brute_force(tmp_path):
    cfg = demo.demo_config()
    inv = demo.make_inventory(count=400)
    client = autodev.AutoDevClient(demo.FakeSession(inv), "k", DB(tmp_path / "t.db"), date(2026, 11, 6))
    series = sorted({x["vehicle"]["series"] for x in inv if x["vehicle"]["drivetrain"] == "AWD"})
    groups = market.plan(cfg, [(s, series) for s in cfg["searches"]])
    checked_multi_page = 0
    for key, params in groups:
        make, model, year, cond, trim = key.split("|")
        prices = sorted(x["retailListing"]["price"] for x in inv
                        if x["vehicle"]["series"] in params["vehicle.series"].split(",")
                        and x["vehicle"]["year"] == int(year) and x["vehicle"]["model"].lower() == model
                        and x["retailListing"]["used"] == (cond == "used"))
        median, total = market.group_median(client, params)
        assert total == len(prices)
        if not prices:
            continue
        if total > demo.FakeSession.FREE_PLAN_PAGE_CAP:
            checked_multi_page += 1
            assert median == prices[total // 2]      # middle listing, fetched by page jump
        else:
            assert median == statistics.median(prices)
    assert checked_multi_page


def test_market_fills_in_new_groups_only(tmp_path):
    cfg = demo.demo_config()
    inv = demo.make_inventory(count=200)
    db = DB(tmp_path / "t.db")
    session = demo.FakeSession(inv)
    client = autodev.AutoDevClient(session, "k", db, date(2026, 11, 6))
    series = sorted({x["vehicle"]["series"] for x in inv if x["vehicle"]["drivetrain"] == "AWD"})
    some = [(cfg["searches"][0], series)]
    first = market.refresh(client, db, cfg, some, date(2026, 11, 6), 900)
    assert not market.missing(db, cfg, some)
    more = some + [(cfg["searches"][1], series)]          # a search/trims were added
    todo = market.missing(db, cfg, more)
    assert todo and all(k.startswith("kia|") for k, _ in todo)
    calls = len(session.calls)
    data = market.refresh(client, db, cfg, more, date(2026, 11, 8), 900, only_missing=True)
    assert len(session.calls) - calls <= 2 * len(todo)   # only the new groups were priced
    assert data["day"] == first["day"] and set(first["groups"]) <= set(data["groups"])
    assert not market.missing(db, cfg, more)


def test_same_day_rerun_reuses_fetch(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTODEV_API_KEY", "test")
    cfg = demo.demo_config()
    cfg["data_dir"] = str(tmp_path / "data")
    cfg["report"]["output_dir"] = str(tmp_path / "reports")
    cfg["scout"]["enabled"] = False
    inv = demo.make_inventory()
    day = date(2026, 11, 6)
    first = demo.FakeSession(inv)
    ctx1, _ = run(cfg, today=day, session=first, send_email=False)
    assert any("auto.dev" in u for u in first.calls)
    again = demo.FakeSession(inv)
    ctx2, _ = run(cfg, today=day, session=again, send_email=False)
    assert not any("auto.dev" in u for u in again.calls)        # nothing spent
    assert ctx2["fetch_stats"]["cached"] and len(ctx2["results"]) == len(ctx1["results"])
    cfg["location"]["radius_miles"] = 100                        # config changed -> fetch again
    changed = demo.FakeSession(inv)
    run(cfg, today=day, session=changed, send_email=False)
    assert any("auto.dev" in u for u in changed.calls)


def test_scout_json_extraction():
    assert scout.extract_json('Here:\n```json\n{"incentives": []}\n```') == {"incentives": []}
    with pytest.raises(ValueError):
        scout.extract_json("no json here")


def test_end_to_end_demo(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTODEV_API_KEY", "test")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    cfg = demo.demo_config()
    cfg["data_dir"] = str(tmp_path / "data")
    cfg["report"]["output_dir"] = str(tmp_path / "reports")
    inv = demo.make_inventory()
    today = date(2026, 11, 6)

    ctx1, _ = run(cfg, today=today - timedelta(days=1), session=demo.FakeSession(inv),
                  send_email=False, demo=True)
    assert ctx1["first_run"]
    results = ctx1["results"]
    assert results
    # Filters: only hybrid + AWD (or flagged unverified) survive, except the
    # 2025 Telluride search, which allows gas.
    assert all(r["is_awd"] is not False for r in results)
    assert all(r["is_hybrid"] is not False for r in results if r["year"] != 2025)
    gas = [r for r in results if r["year"] == 2025]
    assert gas and all(r["is_hybrid"] is False and r["model"] == "Telluride" for r in gas)
    assert any(r["is_awd"] is None for r in results)   # VIN/listing conflicts are flagged
    # Nothing priced above its market median is shown; medians cover the whole market.
    assert all(r["pct_below"] is None or r["pct_below"] >= 0 for r in results)
    assert any(r["comp_basis"] == "same trim, whole market" for r in results)
    # Used cars with a reported accident are dropped; clean ones are shown.
    assert ctx1["rejects"]["accident reported"] > 0
    assert not any(r["accidents"] for r in results)
    assert any(r["accidents"] == 0 for r in results)
    assert ctx1["market_day"] == (today - timedelta(days=1)).isoformat()
    assert ctx1["rejects"]["above market median"] > 0
    # Only hybrid AWD series were requested; paging (20/page) reached everything.
    assert all(s["complete"] for s in ctx1["fetch_stats"]["searches"])
    wanted = [x for x in inv if ("hybrid" in x["vehicle"]["series"] or x["vehicle"]["year"] == 2025)
              and x["vehicle"]["drivetrain"] == "AWD"]
    assert ctx1["fetched"] == len(wanted)

    # Day 2: one car gets cheaper, one new car appears.
    cheaper_vin = results[5]["vin"]
    for x in inv:
        if x["vin"] == cheaper_vin:
            x["retailListing"]["price"] -= 1000
    inv += demo.make_inventory(seed=123, count=3)
    ctx2, path = run(cfg, today=today, session=demo.FakeSession(inv), send_email=False, demo=True)
    by_vin = {r["vin"]: r for r in ctx2["results"]}
    assert by_vin[cheaper_vin]["price_drop"] == 1000
    assert not ctx2["first_run"]
    assert 0 < sum(r["is_new"] for r in ctx2["results"]) <= 3
    html = path.read_text(encoding="utf-8")
    assert "Model-year pricing" in html and cheaper_vin in html
    assert "2025 Kia Telluride (gas)" in html
    # Scout already ran yesterday with every_n_days=1 -> runs again today.
    assert ctx2["scout"]["fresh"]
