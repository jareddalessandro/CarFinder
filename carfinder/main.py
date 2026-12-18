"""Daily run: fetch -> verify -> filter -> score -> scout -> report -> email."""
import argparse
import hashlib
import json
import logging
import os
import sys
import webbrowser
from datetime import date
from pathlib import Path

from . import analyze, autodev, geo, market, net, notify, report, scout, vindecode
from .config import load_config
from .db import DB

log = logging.getLogger("carfinder")
KEEP_REPORTS = 60   # dated report files kept in report.output_dir


def fetch_key(cfg):
    """Changes whenever a setting that affects what auto.dev returns changes."""
    parts = {"params": [autodev.build_params(s, cfg) for s in cfg["searches"]],
             "series": [(analyze.wants_hybrid(s, cfg), analyze.trims_for(s, cfg)) for s in cfg["searches"]],
             "autodev": cfg["autodev"]}
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def fetch_listings(client, cfg, allowance, data_dir, day, refresh):
    """auto.dev rows for today. A same-day re-run reuses the morning's fetch
    (unless the config changed or --refresh) instead of spending more calls."""
    cache = data_dir / f"fetch-{day}.json"
    key = fetch_key(cfg)
    if cache.is_file() and not refresh:
        saved = json.loads(cache.read_text(encoding="utf-8"))
        if saved.get("key") == key:
            log.info("Reusing today's auto.dev fetch (%d listings); use --refresh to fetch again.",
                     len(saved["rows"]))
            return saved["rows"], dict(saved["stats"], calls=0, cached=True)
    rows, stats = autodev.collect(client, cfg, allowance)
    for old in data_dir.glob("fetch-*.json"):
        old.unlink()
    cache.write_text(json.dumps({"key": key, "rows": rows, "stats": stats}), encoding="utf-8")
    return rows, stats


def setup_logging(data_dir, verbose):
    Path(data_dir).mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    handlers = [logging.FileHandler(Path(data_dir) / "carfinder.log", encoding="utf-8")]
    if sys.stdout:   # None under pythonw.exe (the scheduled task)
        handlers.append(logging.StreamHandler(sys.stdout))
    for h in handlers:
        h.setFormatter(fmt)
        root.addHandler(h)


def run(cfg, today=None, session=None, send_email=True, run_scout=True, demo=False, db_path=None,
        refresh=False):
    today = today or date.today()
    day = today.isoformat()
    data_dir = Path(cfg["data_dir"])
    ca_bundle = net.build_ca_bundle(data_dir)
    session = session or net.make_session(ca_bundle)
    db = DB(db_path or data_dir / "carfinder.db")
    try:
        # "First run" = no history from an earlier day (re-running today doesn't count).
        first_run = db.conn.execute(
            "SELECT COUNT(*) FROM listings WHERE first_seen < ?", (day,)).fetchone()[0] == 0

        # 1. Listings
        allowance, month_calls_before = autodev.daily_allowance(
            db, int(cfg["autodev"]["monthly_call_budget"]), today)
        log.info("auto.dev budget: %d calls today (%d used this month)", allowance, month_calls_before)
        client = autodev.AutoDevClient(session, os.environ.get("AUTODEV_API_KEY"), db, today)
        rows, fetch_stats = fetch_listings(client, cfg, allowance, data_dir, day, refresh)
        month_calls = month_calls_before + fetch_stats["calls"]

        # Whole-market medians (weekly): today's fetch stops at max_price.
        market_data = market.load(db) if cfg["market"]["enabled"] else None
        series = [(s, f["series"]) for s, f in zip(cfg["searches"], fetch_stats["searches"])]
        full = cfg["market"]["enabled"] and market.due(db, cfg, today)
        if full or (cfg["market"]["enabled"] and market.missing(db, cfg, series)):
            before = db.calls_since(autodev.PROVIDER, today.replace(day=1).isoformat())
            budget_left = int(cfg["autodev"]["monthly_call_budget"]) - before
            market_data = market.refresh(client, db, cfg, series, today, budget_left,
                                         only_missing=not full) or market_data
            month_calls += db.calls_since(autodev.PROVIDER, today.replace(day=1).isoformat()) - before

        listings = {}
        for row in rows:
            l = autodev.normalize(row)
            if l and (l.vin not in listings or (l.price or 1e9) < (listings[l.vin].price or 1e9)):
                listings[l.vin] = l
        listings = list(listings.values())

        # 2. Verify hybrid/AWD against the VIN
        decodes = vindecode.decode_many(session, db, [l.vin for l in listings], day)
        for l in listings:
            vindecode.verify(l, decodes.get(l.vin))

        # 3. Filter + score
        origin = geo.zip_coords(session, db, cfg["location"]["zip"])
        kept, rejects = analyze.apply_filters(listings, cfg, origin)
        results = analyze.analyze(kept, db, cfg, today, market_data)
        # Compare years and compute medians on everything, then hide the overpriced ones.
        comparison = analyze.year_comparison(results, market_data)
        if cfg["filters"]["hide_above_market"]:
            shown = [r for r in results if r["pct_below"] is None or r["pct_below"] >= 0]
            if len(shown) < len(results):
                rejects["above market median"] = len(results) - len(shown)
            results = shown
        log.info("%d fetched, %d unique, %d match filters", len(rows), len(listings), len(results))

        # 4. AI scout (OpenAI web search)
        scout_info = None
        if cfg["scout"]["enabled"]:
            if run_scout and scout.should_run(db, cfg, today):
                log.info("Running AI scout (%s)...", cfg["scout"]["model"])
                data = scout.run(session, cfg, os.environ.get("OPENAI_API_KEY"), today)
                if data.get("error"):
                    log.warning("Scout: %s", data["error"])
                else:
                    db.save_scout(day, data)
                scout_info = {"data": scout.drop_leases(data), "day": day, "fresh": True}
            else:
                last_day, data = db.last_scout()
                if data:
                    scout_info = {"data": scout.drop_leases(data), "day": last_day,
                                  "fresh": last_day == day}

        # 5. Report
        ctx = {
            "cfg": cfg, "today": day, "results": results, "rejects": rejects,
            "fetch_stats": fetch_stats, "fetched": len(rows), "unique": len(listings),
            "month_calls": month_calls, "market_day": (market_data or {}).get("day"),
            "monthly_budget": cfg["autodev"]["monthly_call_budget"],
            "comparison": comparison, "scout": scout_info,
            "first_run": first_run, "demo": demo,
        }
        out_dir = Path(cfg["report"]["output_dir"])
        out_dir.mkdir(parents=True, exist_ok=True)
        html = report.render_report(ctx)
        report_path = out_dir / f"carfinder-{day}.html"
        report_path.write_text(html, encoding="utf-8")
        (out_dir / "latest.html").write_text(html, encoding="utf-8")
        for old in sorted(out_dir.glob("carfinder-*.html"))[:-KEEP_REPORTS]:
            old.unlink()
        log.info("Report: %s", report_path)

        # 6. Email
        has_changes = any(r["price_drop"] or r["is_new"] for r in results)
        if send_email and cfg["email"]["enabled"]:
            if db.get_kv("emailed") == day:
                log.info("Already emailed today's report; not sending it again.")
            elif has_changes or first_run or not cfg["email"]["only_when_changes"]:
                notify.send_email(cfg, os.environ.get("SMTP_PASSWORD"), report.email_subject(ctx),
                                  report.render_email(ctx), report_path, ca_bundle)
                db.set_kv("emailed", day)
            else:
                log.info("No changes today; email skipped (email.only_when_changes).")

        if cfg["report"]["open_after_run"]:
            webbrowser.open(report_path.as_uri())
        return ctx, report_path
    finally:
        db.close()


def main(argv=None):
    p = argparse.ArgumentParser(description="Daily SUV deal finder.")
    p.add_argument("--config", help="path to config.yaml (default: project folder)")
    p.add_argument("--no-email", action="store_true", help="don't send email this run")
    p.add_argument("--no-scout", action="store_true", help="skip the OpenAI web search this run")
    p.add_argument("--open", action="store_true", help="open the report when done")
    p.add_argument("--refresh", action="store_true",
                   help="fetch listings again even if they were already fetched today")
    p.add_argument("--demo", action="store_true",
                   help="offline demo with sample data (no API keys or network needed)")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv)

    from . import demo
    cfg = demo.demo_config() if args.demo else load_config(args.config)
    if args.open:
        cfg["report"]["open_after_run"] = True
    setup_logging(cfg["data_dir"], args.verbose)

    try:
        if args.demo:
            demo.run_demo(cfg)
        else:
            run(cfg, send_email=not args.no_email, run_scout=not args.no_scout, refresh=args.refresh)
    except autodev.AutoDevError as e:
        log.error("%s", e)
        return 2
    except Exception:
        log.exception("Run failed")
        return 1
    return 0
