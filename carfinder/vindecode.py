"""Hybrid/AWD verification using NHTSA's free vPIC VIN decoder.

Dealer feeds are sometimes wrong about drivetrain or fuel, so each VIN is
decoded once (cached forever) and compared with what the listing claims.
"""
import logging

from . import net

log = logging.getLogger(__name__)

VPIC_BATCH_URL = "https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVINValuesBatch/"
BATCH_SIZE = 50
KEEP_FIELDS = ("ModelYear", "Make", "Model", "Trim", "DriveType", "FuelTypePrimary",
               "FuelTypeSecondary", "ElectrificationLevel", "ErrorCode")

AWD_TERMS = ("awd", "all-wheel", "all wheel", "4wd", "4x4", "four-wheel", "four wheel", "4-wheel")
NOT_AWD_TERMS = ("fwd", "front-wheel", "front wheel", "4x2", "2wd", "rwd", "rear-wheel", "rear wheel")


def decode_many(session, db, vins, today):
    vins = sorted(set(vins))
    cached = db.get_decodes(vins)
    missing = [v for v in vins if v not in cached]
    for i in range(0, len(missing), BATCH_SIZE):
        batch = missing[i:i + BATCH_SIZE]
        try:
            resp = net.request(session, "POST", VPIC_BATCH_URL,
                               data={"format": "json", "data": ";".join(batch)})
            resp.raise_for_status()
            results = resp.json().get("Results") or []
        except Exception as e:  # NHTSA is a nice-to-have; never fail the run over it
            log.warning("NHTSA VIN decode failed for %d VINs: %s", len(batch), e)
            continue
        for item in results:
            vin = (item.get("VIN") or "").upper()
            if vin:
                data = {k: item.get(k) or "" for k in KEEP_FIELDS}
                db.put_decode(vin, today, data)
                cached[vin] = data
        db.commit()
    return cached


def classify_drive(text):
    """True = AWD/4WD, False = 2WD, None = unknown or ambiguous."""
    t = (text or "").lower()
    awd = any(term in t for term in AWD_TERMS)
    two = any(term in t for term in NOT_AWD_TERMS)
    if awd == two:
        return None
    return awd


def classify_fuel(text):
    """True = hybrid (non plug-in), False = something else, None = unknown."""
    t = (text or "").lower()
    if not t:
        return None
    if "plug-in" in t or "phev" in t:
        return False
    if "hybrid" in t or "hev" in t:
        return True
    if any(w in t for w in ("gas", "diesel", "electric", "bev", "flex")):
        return False
    return None


def vin_hybrid(decode):
    level = (decode.get("ElectrificationLevel") or "").lower()
    if level:
        return classify_fuel(level)
    fuels = {(decode.get("FuelTypePrimary") or "").lower(),
             (decode.get("FuelTypeSecondary") or "").lower()} - {""}
    if not fuels:
        return None
    # Gas + electric without an electrification level is still a hybrid.
    return "electric" in fuels and "gasoline" in fuels


def resolve(listing_value, vin_value):
    """Combine two True/False/None claims. Disagreement -> None (unverified)."""
    if listing_value is None:
        return vin_value
    if vin_value is None or vin_value == listing_value:
        return listing_value
    return None


def verify(listing, decode):
    decode = decode or {}
    listing_hybrid = classify_fuel(listing.listing_fuel)
    if listing_hybrid is None and "hybrid" in listing.trim.lower():
        listing_hybrid = True
    vin_hyb = vin_hybrid(decode)
    listing.is_hybrid = resolve(listing_hybrid, vin_hyb)
    if listing_hybrid is not None and vin_hyb is not None and listing_hybrid != vin_hyb:
        listing.notes.append(
            f"Hybrid unclear: listing says {listing.listing_fuel or '?'}, "
            f"VIN decodes as {decode.get('ElectrificationLevel') or decode.get('FuelTypePrimary')}"
        )
    elif listing.is_hybrid is None:
        listing.notes.append("Hybrid not confirmed")

    listing_awd = classify_drive(listing.listing_drive)
    vin_awd = classify_drive(decode.get("DriveType"))
    listing.is_awd = resolve(listing_awd, vin_awd)
    if listing_awd is not None and vin_awd is not None and listing_awd != vin_awd:
        listing.notes.append(
            f"Drivetrain unclear: listing says {listing.listing_drive}, "
            f"VIN decodes as {decode.get('DriveType')}"
        )
    elif listing.is_awd is None:
        listing.notes.append("AWD not confirmed")

    listing.vin_trim = decode.get("Trim") or ""
