# Coin

A personal investment signal monitor for macOS. Watches live market data, macro signals, and news daily — and tells you exactly when to buy, adjust, hold, or activate your recession reserve.

## What it does

Every weekday morning it:
1. Pulls live prices for all portfolio tickers
2. Calculates the weekly S&P 500 % drop to determine your DCA dip-trigger tier
3. Checks three recession macro signals (unemployment, yield curve, market drawdown)
4. Scrapes and AI-summarizes relevant financial news
5. Produces a **weekly action recommendation**: deploy at 1×, 1.5×, 2×, or 2.5×

You see this as:
- A **menubar icon** (green/amber/red) showing current alert status at a glance
- A **local dashboard** at `http://localhost:8501` with full detail
- A **macOS notification** every Monday morning with that week's action

## Setup

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Get free API keys

| Service | Where | Cost |
|---|---|---|
| FRED (macro data) | https://fred.stlouisfed.org/docs/api/api_key.html | Free, instant |
| NewsAPI (news) | https://newsapi.org/register | Free, 100 req/day |
| Anthropic (AI) | https://console.anthropic.com | ~$5 credit lasts months |

### 3. Configure `config.yaml`

Open `config.yaml` and replace the placeholder values:

```yaml
api_keys:
  fred: "YOUR_FRED_API_KEY"
  news_api: "YOUR_NEWSAPI_KEY"
  anthropic: "YOUR_ANTHROPIC_KEY"
```

All three keys are optional — the app degrades gracefully:
- No Anthropic key → rule-based signal scoring (still functional)
- No FRED key → macro signals unavailable
- No NewsAPI key → RSS feeds only (still gets news)

### 4. Run

```bash
python run.py
```

The menubar icon appears in your macOS menu bar. The dashboard opens automatically at `http://localhost:8501`.

### 5. Auto-start on login (optional)

Add `python /path/to/investment-monitor/run.py` to your macOS Login Items, or create a launchd plist.

---

## Project structure

```
investment-monitor/
├── run.py                   # Entry point — start here
├── config.yaml              # API keys, tickers, thresholds
├── profile.yaml             # Your financial profile for adaptive engine
├── requirements.txt
│
├── app/
│   ├── menubar.py           # macOS menubar icon + menu
│   ├── dashboard.py         # Streamlit dashboard (5 pages)
│   ├── scheduler.py         # Background daily + weekly job runner
│   └── notifier.py          # macOS notifications
│
├── data/
│   ├── market.py            # yfinance: prices, weekly changes, drawdowns
│   ├── macro.py             # FRED API: unemployment, yield curve
│   ├── news.py              # RSS + NewsAPI: headline fetcher
│   └── db.py                # SQLite: all persistent storage
│
├── signals/
│   ├── dip_trigger.py       # Weekly drop → tier calculator
│   ├── recession.py         # 3-trigger recession monitor
│   ├── portfolio.py         # Plan progress tracker
│   └── adaptive.py          # AI-powered plan recalibration engine
│
├── ai/
│   └── analyzer.py          # Claude: news summarization + signal scoring
│
├── reports/
│   └── weekly.py            # Monday morning report assembler
│
└── storage/
    └── monitor.db           # SQLite database (auto-created)
```

---

## Dashboard pages

| Page | What you see |
|---|---|
| This Week's Action | Deploy amount, multiplier, per-ticker breakdown, AI reasoning |
| Signal Monitor | Recession trigger cards, dip tier history chart, yield curve chart |
| Portfolio | Current prices, 30-day charts, plan progress |
| News & AI Summary | Claude-generated market summary, raw headlines |
| Report History | Last 12 weeks as table + charts |
| Update Financial Profile | Tell the app what changed, get AI-powered plan recalibration |

---

## Dip trigger tiers

| S&P 500 weekly drop | Tier | Multiplier |
|---|---|---|
| 0% – 1.99% | Normal week | 1× |
| 2% – 3.99% | Minor dip | 1.5× |
| 4% – 5.99% | Real pullback | 2× |
| 6%+ | Flash crash | 2.5× |

## Recession triggers (3 total)

1. **Unemployment** rises above 4.8%
2. **Yield curve uninverts** (crosses from negative to positive after 60+ days inverted)
3. **S&P 500** falls 20%+ from its 52-week high

| Triggers firing | Reserve action |
|---|---|
| 0 or 1 | Hold reserve in SGOV |
| 2 | Deploy $15,000 → BND + GLD |
| 3 | Deploy full $30,000 → VHT, BND, VOO |

---

## Error handling

The app is designed to never crash due to external API failures:

- **yfinance down** → uses last cached DB price
- **FRED API down** → uses last cached macro values
- **NewsAPI rate limit** → falls back to RSS only
- **Anthropic API down** → uses rule-based signal scoring
- **Streamlit crash** → menubar app continues; shows "Dashboard offline"

All errors are logged to `monitor.log` in the project root.
