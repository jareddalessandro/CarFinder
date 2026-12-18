"""AI deal scout: asks an OpenAI model (with web search) for incentives,
advertised dealer specials and market chatter that listing feeds don't carry."""
import json
import logging
import re
from datetime import date

from . import analyze, net

log = logging.getLogger(__name__)

RESPONSES_URL = "https://api.openai.com/v1/responses"

PROMPT = """You are a car-buying research assistant. Today is {today}.
The buyer wants {wants}, in any of:
{vehicles}
and will travel up to {radius} miles from ZIP {zip}. They are BUYING (cash or a loan),
not leasing: ignore lease offers and lease payments entirely.

Search the web thoroughly (manufacturer offer pages for {makes}, dealer specials pages
near {zip}, Edmunds/KBB/Cars.com incentive pages, and owner forums/Reddit price-paid
threads) and report:
1. Current manufacturer purchase incentives that apply to these exact model years and
   powertrains in the buyer's region: cash back, APR financing, loyalty/conquest,
   military/college, and clearance money on leftover new prior-model-year cars.
   Include amounts, terms and expiration dates.
2. Specific advertised dealer deals near the buyer at or below MSRP (include VIN or
   stock number if shown).
3. Recent "price paid" reports for these vehicles (discount off MSRP, region).
4. Anything else useful: upcoming model-year or generation changeover, supply levels,
   whether the newer model year carries a price premium over the older one and why.

Only include facts you found in a source today; don't guess. Every item needs a
source URL. Reply with ONLY a JSON object, no prose, in exactly this shape:
{{"incentives": [{{"model": "", "years": "", "type": "cash|apr|loyalty|conquest|other",
   "summary": "", "amount": "", "expires": "", "region": "", "source_url": ""}}],
 "dealer_deals": [{{"vehicle": "", "price": "", "dealer": "", "location": "",
   "summary": "", "source_url": ""}}],
 "price_paid": [{{"vehicle": "", "summary": "", "source_url": ""}}],
 "notes": [{{"summary": "", "source_url": ""}}]}}"""


LEASE_WORDS = re.compile(r"\b(lease|leases|leasing|lessee|lessees)\b", re.I)
SECTIONS = ("incentives", "dealer_deals", "price_paid", "notes")


def drop_leases(data):
    """Remove lease offers (the buyer isn't leasing), in case the model includes them anyway."""
    if not data:
        return data
    out = dict(data)
    for key in SECTIONS:
        items = data.get(key)
        if isinstance(items, list):
            out[key] = [x for x in items if not (isinstance(x, dict) and (
                str(x.get("type", "")).lower() == "lease"
                or LEASE_WORDS.search(" ".join(str(v) for k, v in x.items() if k != "source_url"))))]
    return out


def should_run(db, cfg, today: date):
    if not cfg["scout"]["enabled"]:
        return False
    last_day, _ = db.last_scout()
    if not last_day:
        return True
    return (today - date.fromisoformat(last_day)).days >= int(cfg["scout"]["every_n_days"])


def build_prompt(cfg, today: date):
    lines = []
    for s in cfg["searches"]:
        trims = analyze.trims_for(s, cfg)
        lines.append(f"- {'/'.join(map(str, s['years']))} {s['make']} {s['model']}: "
                     + ("hybrid powertrain only" if analyze.wants_hybrid(s, cfg) else "any powertrain")
                     + (f", trims {', '.join(trims)}" if trims else ""))
    vehicles = "\n".join(lines)
    makes = ", ".join(sorted({s["make"] for s in cfg["searches"]}))
    f = cfg["filters"]
    conditions = {c.lower() for c in f["conditions"]}
    if conditions == {"new"}:
        wants = "new cars only"
    elif "new" not in conditions:
        wants = "used cars only" if "used" in conditions else "certified pre-owned cars only"
    else:
        wants = "new or lightly used cars"
    if f["awd_only"]:
        wants = "AWD " + wants
    return PROMPT.format(today=today.isoformat(), vehicles=vehicles, makes=makes, wants=wants,
                         radius=cfg["location"]["radius_miles"], zip=cfg["location"]["zip"])


def extract_json(text):
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in model output")
    return json.loads(text[start:end + 1])


def parse_response(body):
    """Pull the final text and any cited URLs out of a Responses API result."""
    texts, citations = [], []
    for item in body.get("output") or []:
        if item.get("type") != "message":
            continue
        for part in item.get("content") or []:
            if part.get("type") == "output_text":
                texts.append(part.get("text") or "")
                for ann in part.get("annotations") or []:
                    if ann.get("type") == "url_citation" and ann.get("url"):
                        citations.append({"url": ann["url"], "title": ann.get("title") or ann["url"]})
    return "\n".join(texts), citations


def run(session, cfg, api_key, today: date):
    if not api_key:
        return {"error": "OPENAI_API_KEY is not set; skipped the AI scout."}
    payload = {
        "model": cfg["scout"]["model"],
        "tools": [{"type": "web_search"}],
        "input": build_prompt(cfg, today),
    }
    try:
        resp = net.request(session, "POST", RESPONSES_URL, json=payload, timeout=600, retries=2,
                           headers={"Authorization": f"Bearer {api_key}"})
    except Exception as e:
        return {"error": f"OpenAI request failed: {e}"}
    if resp.status_code != 200:
        return {"error": f"OpenAI HTTP {resp.status_code}: {resp.text[:400]}"}

    body = resp.json()
    text, citations = parse_response(body)
    result = {"model": body.get("model") or cfg["scout"]["model"], "citations": citations}
    try:
        result.update(extract_json(text))
    except ValueError as e:
        log.warning("Scout reply wasn't valid JSON (%s); keeping raw text.", e)
        result["raw_text"] = text
    usage = body.get("usage") or {}
    result["tokens"] = usage.get("total_tokens")
    return result
