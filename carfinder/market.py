"""True market medians.

The daily fetch only sees listings under filters.max_price, so medians computed
from it describe the cheap end of the market, not the market. This prices each
(year, trim, new/used) group against every listing in the radius, with no price
cap, in about two calls per group: page 1 gives the group's total, and since
results are sorted by price, the page holding listing total/2 holds the median.
Medians move slowly, so this runs every market.refresh_days."""
import logging
import statistics
from collections import defaultdict
from datetime import date

from . import analyze, autodev

log = logging.getLogger(__name__)

KV_KEY = "market"


def group_key(make, model, year, cond, trim):
    """cond is 'new' or 'used' (CPO counts as used); trim is analyze.trim_key()."""
    return "|".join((make.lower(), model.lower(), str(year), cond, trim))


def load(db):
    return db.get_kv(KV_KEY)


def due(db, cfg, today: date):
    saved = load(db)
    if not saved:
        return True
    return (today - date.fromisoformat(saved["day"])).days >= int(cfg["market"]["refresh_days"])


def missing(db, cfg, series_by_search):
    """Groups never priced yet (e.g. a trim was just added to the config)."""
    saved = load(db)
    if not saved:
        return []
    tried = set(saved.get("planned") or saved["groups"])
    return [g for g in plan(cfg, series_by_search) if g[0] not in tried]


def plan(cfg, series_by_search):
    """[(key, params)] for every group worth pricing. series_by_search pairs each
    configured search with the series names the daily fetch chose for it."""
    conds = {c.lower() for c in cfg["filters"]["conditions"]}
    wanted = [c for c in ("new", "used") if c in conds or (c == "used" and "cpo" in conds)]
    out = []
    for search, series in series_by_search:
        if not series:
            continue
        by_trim = defaultdict(list)
        for name in series:
            by_trim[analyze.trim_key(autodev.series_trim(name))].append(name)
        base = autodev.build_params(search, cfg)
        for k in ("retailListing.price", "retailListing.used", "retailListing.cpo"):
            base.pop(k, None)
        for year in sorted({int(y) for y in search["years"]}):
            for trim, names in sorted(by_trim.items()):
                for cond in wanted:
                    params = dict(base, **{
                        "vehicle.year": str(year),
                        "vehicle.series": ",".join(names),
                        "retailListing.used": "false" if cond == "new" else "true",
                    })
                    out.append((group_key(search["make"], search["model"], year, cond, trim), params))
    return out


def _price(row):
    p = autodev._int((row.get("retailListing") or {}).get("price"))
    return p if p and p >= 10000 else None   # skip placeholder prices like $37


def group_median(client, params):
    """(median, total) for one group, or (None, total) if it can't be found."""
    rows, _, total = client.get_page(dict(params, includes="total"), 1)
    if not rows:
        return None, total or 0
    total = total or len(rows)
    if total <= len(rows):
        prices = [p for p in map(_price, rows) if p]
        return (statistics.median(prices) if prices else None), total
    size = len(rows)              # the real page size (the free plan caps it)
    mid = total // 2
    page = mid // size + 1
    if page > autodev.MAX_PAGE_NUMBER:
        return None, total
    mid_rows, _, _ = client.get_page(params, page)
    i = mid % size
    return (_price(mid_rows[i]) if i < len(mid_rows) else None), total


def refresh(client, db, cfg, series_by_search, today: date, budget_left, only_missing=False):
    """Price every planned group (or just the never-priced ones) if the budget
    allows; returns the saved data or None."""
    saved = load(db) if only_missing else None
    groups = missing(db, cfg, series_by_search) if saved else plan(cfg, series_by_search)
    if not groups:
        return None
    if budget_left < 2 * len(groups) + int(cfg["market"]["reserve_calls"]):
        log.info("Market medians: skipped refresh (%d groups need ~%d calls, %d left this month).",
                 len(groups), 2 * len(groups), budget_left)
        return None
    medians = dict(saved["groups"]) if saved else {}
    priced = 0
    for key, params in groups:
        try:
            median, total = group_median(client, params)
        except autodev.BudgetExhausted as e:
            log.warning("Market medians: %s", e)
            break
        if median:
            medians[key] = {"median": median, "count": total}
            priced += 1
    planned = set(saved.get("planned") or saved["groups"]) if saved else set()
    # A fill-in keeps the original day, so the weekly full refresh stays on schedule.
    data = {"day": saved["day"] if saved else today.isoformat(), "groups": medians,
            "planned": sorted(planned | {key for key, _ in groups})}
    db.set_kv(KV_KEY, data)
    log.info("Market medians: priced %d of %d %sgroups against the whole market.",
             priced, len(groups), "new " if saved else "")
    return data
