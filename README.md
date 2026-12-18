# CarFinder

Daily deal search for hybrid AWD **2026/2027 Hyundai Palisade** and **2027 Kia Telluride**
(new and used). Each run:

1. **Listings** — pulls dealer inventory near your ZIP from the [auto.dev](https://auto.dev)
   listings API, cheapest first, spreading the free plan's 1,000 calls/month evenly.
2. **Verification** — decodes every VIN with NHTSA's free vPIC service and cross-checks the
   dealer's hybrid/AWD claims. Mismatches are flagged (and ranked lower) instead of trusted.
3. **Scoring** — compares each car to the median price of the same model/year/trim/condition,
   adds bonuses for long time on the lot and price cuts, and tracks price history in SQLite.
4. **AI scout** — an OpenAI model with web search looks for manufacturer incentives, advertised
   dealer specials and "price paid" reports that listing feeds don't include.
5. **Report** — writes `reports/latest.html` (plus a dated copy) and optionally emails you
   new listings, price drops and the top deals, with the full report attached.

The report also has a **2026 vs 2027 Palisade** table showing the median price difference per trim.

## Setup

```powershell
pip install -r requirements.txt
copy config.example.yaml config.yaml   # set your ZIP, radius, trims, price cap
copy .env.example .env                 # add your keys
python run.py --demo --open            # offline preview with fake data, no keys needed
python run.py --open                   # real run (or double-click CarFinder.bat / the Desktop shortcut)
.\install_task.ps1                     # run every day at 7:00 AM (-At "6:30PM" to change)
```

Keys (in `.env`):

| Key | Where | Needed for |
| --- | --- | --- |
| `AUTODEV_API_KEY` | auto.dev → sign up → Starter (free) | listings (required) |
| `OPENAI_API_KEY` | platform.openai.com/api-keys | AI scout (`scout.enabled`) |
| `SMTP_PASSWORD` | Gmail App Password (needs 2-Step Verification) | email (`email.enabled`) |

## Useful flags

- `--no-email`, `--no-scout` — skip those steps for one run
- `--open` — open the report in your browser when done
- `--refresh` — fetch listings again; by default a second run on the same day reuses the morning's fetch (no API calls)
- `-v` — verbose logging (log file: `data/carfinder.log`)

## Notes

- **Budget:** `autodev.monthly_call_budget` (default 900) is divided over the days left in the
  month. The free plan may cap pages at 20 listings, so a big radius can mean the most expensive
  listings aren't fetched. The Coverage section of the report says whether each search finished.
- **Cost:** the AI scout costs a few cents per run in OpenAI usage (web search plus tokens).
  Set `scout.every_n_days` to run it less often.
- **Antivirus HTTPS scanning** (Avast/AVG) is handled automatically by adding its root
  certificate to the CA bundle. Set `CARFINDER_EXTRA_CA` to a .pem path for other products.
- Prices from the scout are AI-summarized from web pages; always confirm with the dealer.
- Run tests with `python -m pytest`.
