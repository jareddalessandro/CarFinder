# CarFinder

A daily deal finder for the cars you're shopping for. Tell it which makes, models and years you
want, your ZIP code and how far you'll travel. It checks dealer inventory every day, works out
which listings are good deals, and gives you a report (and optionally an email) with the best
prices, new listings and price cuts.

Each run:

1. **Listings**: pulls dealer inventory near your ZIP from the [auto.dev](https://auto.dev)
   listings API, cheapest first, spreading the free plan's 1,000 calls/month evenly.
2. **Verification**: decodes every VIN with NHTSA's free vPIC service and checks the dealer's
   hybrid/AWD claims if you filter on those. Listings that don't match are flagged and ranked
   lower instead of trusted.
3. **Scoring**: compares each car to the median price of the same model/year/trim/condition,
   adds bonuses for long time on the lot and price cuts, and tracks price history in SQLite.
4. **AI scout** (optional): an OpenAI model with web search looks for manufacturer incentives,
   advertised dealer specials and "price paid" reports that listing feeds don't include.
5. **Report**: writes `reports/latest.html` (plus a dated copy) and can email you new
   listings, price drops and the top deals, with the full report attached.

If you search more than one model year of the same car, the report also has a table showing
the median price difference between years for each trim.

## Setup

Requires Python 3.10+. The scheduled-task script and `CarFinder.bat` are for Windows; on
macOS/Linux, run `python run.py` from cron instead.

```powershell
pip install -r requirements.txt
copy config.example.yaml config.yaml   # set your ZIP, radius, the cars you want, price cap
copy .env.example .env                 # add your keys
python run.py --demo --open            # offline preview with sample data, no keys needed
python run.py --open                   # real run (or double-click CarFinder.bat)
.\install_task.ps1                     # run every day at 7:00 AM (-At "6:30PM" to change)
```

### Choosing what to search for

Edit the `searches` list in `config.yaml`. Each entry is a make, a model and the model years
you'd consider:

```yaml
searches:
  - make: Toyota
    model: RAV4
    years: [2025, 2026]
  - make: Honda
    model: Civic
    years: [2024]
```

Then narrow results under `filters`:

- `conditions`: any of `new`, `used`, `cpo`
- `max_price`, `max_used_miles`: caps (or `null` for none)
- `hybrid_only`, `awd_only`: only hybrids and/or only all-wheel drive. A single search can
  override `hybrid_only` for its own years. (`awd_only` asks auto.dev for "AWD", so vehicles
  listed as 4WD, like many trucks, may not show up.)
- `trims`: optional list of trims you'd accept, per model
- `exclude_accidents`, `hide_above_market`: skip cars with a reported accident, or priced
  above the market median

`config.example.yaml` explains every setting.

### Keys (in `.env`)

| Key | Where | Needed for |
| --- | --- | --- |
| `AUTODEV_API_KEY` | auto.dev → sign up → Starter (free) | listings (required) |
| `OPENAI_API_KEY` | platform.openai.com/api-keys | AI scout (`scout.enabled`) |
| `SMTP_PASSWORD` | Gmail App Password (needs 2-Step Verification) | email (`email.enabled`) |

No OpenAI key? Set `scout.enabled: false` in `config.yaml`. Everything else still works.

## Useful flags

- `--no-email`, `--no-scout`: skip those steps for one run
- `--open`: open the report in your browser when done
- `--refresh`: fetch listings again. By default, a second run on the same day reuses that
  day's fetch (no API calls).
- `-v`: verbose logging (log file: `data/carfinder.log`)

## Notes

- **Budget:** `autodev.monthly_call_budget` (default 900) is divided over the days left in the
  month. More searches and a bigger radius use more calls. The free plan may cap pages at 20
  listings, so a big radius can mean the most expensive listings aren't fetched. The Coverage
  section of the report says whether each search finished.
- **Cost:** the AI scout costs a few cents per run in OpenAI usage (web search plus tokens).
  Set `scout.every_n_days` to run it less often.
- **US only:** listings and VIN decoding cover the US, and locations are 5-digit ZIP codes.
- **Antivirus HTTPS scanning** (Avast/AVG) is handled automatically by adding its root
  certificate to the CA bundle. Set `CARFINDER_EXTRA_CA` to a .pem path for other products.
- Prices from the scout are AI-summarized from web pages; always confirm with the dealer.
- Run tests with `python -m pytest`.

## License

MIT. See [LICENSE](LICENSE).
