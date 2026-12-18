"""Shared HTTP session: CA bundle handling and polite retries."""
import logging
import os
import time
from pathlib import Path

import certifi
import requests

log = logging.getLogger(__name__)

USER_AGENT = "CarFinder/1.0 (personal daily deal search)"

# Antivirus "web shields" (Avast/AVG) re-sign HTTPS traffic with their own root
# certificate. Windows trusts it, but Python's certifi bundle does not.
EXTRA_CA_CANDIDATES = [
    r"C:\ProgramData\Avast Software\Avast\wscert.pem",
    r"C:\ProgramData\AVG\Antivirus\wscert.pem",
]


def build_ca_bundle(data_dir):
    """Return a CA bundle path: certifi plus any local interception roots."""
    extras = [os.environ.get("CARFINDER_EXTRA_CA"), os.environ.get("NODE_EXTRA_CA_CERTS")]
    extras += EXTRA_CA_CANDIDATES
    found = []
    for p in extras:
        if p and Path(p).is_file() and p not in found:
            found.append(p)
    if not found:
        return certifi.where()

    out = Path(data_dir) / "ca-bundle.pem"
    out.parent.mkdir(parents=True, exist_ok=True)
    parts = [Path(certifi.where()).read_text(encoding="utf-8")]
    parts += [Path(p).read_text(encoding="utf-8", errors="ignore") for p in found]
    out.write_text("\n".join(parts), encoding="utf-8")
    log.debug("CA bundle includes extra roots: %s", found)
    return str(out)


def make_session(ca_bundle):
    s = requests.Session()
    s.verify = ca_bundle
    s.headers["User-Agent"] = USER_AGENT
    return s


def request(session, method, url, retries=4, **kwargs):
    """Send a request, retrying connection errors, 429 and 5xx with backoff."""
    kwargs.setdefault("timeout", 60)
    for attempt in range(retries + 1):
        try:
            resp = session.request(method, url, **kwargs)
        except requests.RequestException as e:
            if attempt == retries:
                raise
            wait = 2 ** attempt * 2
            log.warning("%s %s failed (%s); retrying in %ss", method, url, e, wait)
            time.sleep(wait)
            continue
        if resp.status_code == 429 or resp.status_code >= 500:
            if attempt == retries:
                return resp
            retry_after = resp.headers.get("Retry-After", "")
            wait = int(retry_after) if retry_after.isdigit() else 2 ** attempt * 2
            log.warning("%s %s -> HTTP %s; retrying in %ss", method, url, resp.status_code, wait)
            time.sleep(min(wait, 120))
            continue
        return resp
