# Coin — Project Plan
> Build a polished local Mac app that watches live market data, news, and macro signals daily, and tells the user exactly when to buy, adjust, hold, or activate the recession reserve — based on their pre-defined investment playbook.

---

## 1. What This App Does

This is a **personal investment signal monitor**, not a trading bot. It never executes trades. It watches, analyzes, and alerts. The user acts.

Every weekday morning it:
1. Pulls live prices for all portfolio tickers
2. Calculates the weekly S&P 500 % drop (to determine the DCA dip-trigger tier)
3. Checks three recession macro signals (unemployment, yield curve, market drawdown)
4. Scrapes and AI-summarizes relevant financial news
5. Produces a **weekly action recommendation**: deploy at 1×, 1.5×, 2×, or 2.5× — or activate the recession reserve

The user sees this as:
- A **menubar icon** (green/amber/red) that shows current alert status at a glance
- A **local dashboard** (Streamlit, opens in browser) with full detail
- A **macOS notification** every Monday morning with that week's action

---

## 2. Tech Stack

| Layer | Tool | Why |
|---|---|---|
| Language | Python 3.11+ | Best ecosystem for finance/data |
| Market data | `yfinance` | Free, Yahoo Finance, covers all tickers |
| Macro data | `fredapi` | Free FRED API — unemployment, yield curve |
| News | `feedparser` + `newsapi-python` | RSS (free) + NewsAPI free tier |
| AI analysis | `anthropic` SDK | Claude API for news summarization & signal scoring |
| Menubar app | `rumps` | Lightweight macOS menubar in Python |
| Dashboard | `streamlit` | Fast local web UI, no frontend code needed |
| Scheduler | `schedule` + `threading` | Runs background checks without blocking UI |
| Storage | `sqlite3` (stdlib) | Zero-dependency local DB for history & alerts |
| Notifications | `subprocess` + `osascript` | Native macOS notifications, no extra deps |
| Config | `pyyaml` | Human-readable config file |
| Charts | `plotly` | Interactive charts in the Streamlit dashboard |

---

## 3. Project Structure

```
investment-monitor/
├── plan.md                  # This file
├── README.md                # Setup instructions (generate this)
├── requirements.txt         # All pip dependencies
├── config.yaml              # User config: API keys, tickers, thresholds
├── run.py                   # Single entry point — starts everything
│
├── app/
│   ├── menubar.py           # rumps menubar app (icon, menu items, status)
│   ├── dashboard.py         # Streamlit dashboard (run as subprocess)
│   ├── scheduler.py         # Background job runner (daily + weekly checks)
│   └── notifier.py          # macOS notification sender
│
├── data/
│   ├── market.py            # yfinance: prices, weekly % changes, drawdowns
│   ├── macro.py             # FRED API: unemployment rate, yield curve spread
│   ├── news.py              # RSS feeds + NewsAPI: headline fetcher
│   └── db.py                # SQLite: read/write all stored data
│
├── signals/
│   ├── dip_trigger.py       # Weekly drop → tier calculator (1×/1.5×/2×/2.5×)
│   ├── recession.py         # 3-trigger recession monitor + reserve logic
│   └── portfolio.py         # Track plan progress: weeks deployed, capital used
│
├── ai/
│   └── analyzer.py          # Claude API: news summarization + signal scoring
│
├── reports/
│   └── weekly.py            # Assembles Monday morning action report
│
└── storage/
    └── monitor.db           # SQLite database (auto-created on first run)
```

---

## 4. Configuration File (`config.yaml`)

The app reads all user-specific settings from here. Never hardcode values.

```yaml
# ── API Keys ──────────────────────────────────────────────────────────────────
api_keys:
  fred: "YOUR_FRED_API_KEY"          # https://fred.stlouisfed.org/docs/api/api_key.html (free)
  news_api: "YOUR_NEWSAPI_KEY"       # https://newsapi.org (free tier = 100 req/day)
  anthropic: "YOUR_ANTHROPIC_KEY"    # https://console.anthropic.com

# ── Investment Plan ────────────────────────────────────────────────────────────
plan:
  weekly_base_amount: 10000          # Base weekly deployment ($)
  total_weeks: 36                    # Total plan duration
  current_week: 1                    # Update this each week (or auto-track)
  recession_reserve: 30000           # Amount held in SGOV for recession trigger

  # Phase definitions (weeks inclusive)
  phases:
    - name: "Phase 1 — Defensive Core"
      weeks: [1, 9]
      base: 10000
    - name: "Phase 2 — Balanced Growth"
      weeks: [10, 18]
      base: 10000
    - name: "Phase 3 — Opportunistic"
      weeks: [19, 27]
      base: 10000
    - name: "Phase 4 — 2027 Bridge"
      weeks: [28, 36]
      base: 5000

# ── Dip Trigger Tiers ─────────────────────────────────────────────────────────
dip_tiers:
  - label: "Normal week"
    min_drop: 0.0
    max_drop: 1.99
    multiplier: 1.0
  - label: "Minor dip"
    min_drop: 2.0
    max_drop: 3.99
    multiplier: 1.5
  - label: "Real pullback"
    min_drop: 4.0
    max_drop: 5.99
    multiplier: 2.0
  - label: "Flash crash"
    min_drop: 6.0
    max_drop: 999
    multiplier: 2.5

# ── Tickers to Monitor ────────────────────────────────────────────────────────
tickers:
  plan_positions:           # Tickers in the weekly investment plan
    - VOO
    - QQQ
    - VHT
    - XLP
    - XLE
    - XOM
    - CVX
    - NVDA
    - EFA
    - GLD
    - BND

  existing_holdings:        # Already-owned positions to track
    - MSFT
    - TSLA
    - AMZN
    - NVDA
    - EPD
    - SU
    - STWD
    - OWLT
    - B
    - IVR

  benchmark: "^GSPC"        # S&P 500 index for weekly drop calculation

# ── Recession Triggers ────────────────────────────────────────────────────────
recession_triggers:
  unemployment:
    fred_series: "UNRATE"           # Monthly unemployment rate
    threshold: 4.8                  # Alert if rate rises above this %
  yield_curve:
    fred_series_2yr: "DGS2"         # 2-year Treasury yield
    fred_series_10yr: "DGS10"       # 10-year Treasury yield
    alert_on_uninversion: true      # True = alert when spread goes positive after negative
  market_drawdown:
    ticker: "^GSPC"
    threshold_pct: -20.0            # Alert if S&P 500 is 20%+ below its rolling 52-week high

# ── News Sources ──────────────────────────────────────────────────────────────
news:
  rss_feeds:
    - url: "https://feeds.reuters.com/reuters/businessNews"
      name: "Reuters Business"
    - url: "https://feeds.a.dj.com/rss/RSSMarketsMain.xml"
      name: "WSJ Markets"
    - url: "https://feeds.content.dowjones.io/public/rss/mw_realtimeheadlines"
      name: "MarketWatch"
    - url: "https://search.cnbc.com/rs/search/combinedcearchdata=1&id=100003114&view=rss"
      name: "CNBC Markets"

  newsapi_keywords:           # Keywords for targeted news search
    - "Iran oil market"
    - "Federal Reserve rate cut"
    - "S&P 500 recession"
    - "NVDA earnings"
    - "MSFT outlook"
    - "energy sector"
    - "unemployment rate"
    - "yield curve"

  max_articles_per_run: 20
  lookback_hours: 24

# ── Alert Settings ─────────────────────────────────────────────────────────────
alerts:
  weekly_report_day: "Monday"       # Day to send weekly action report
  weekly_report_time: "08:00"       # Time (local) for Monday report
  daily_check_time: "09:30"         # Daily market open check

  menubar_colors:
    green: "All clear — deploy normally"
    amber: "Watch signals elevated — review dashboard"
    red: "Action required — see report"

# ── Dashboard ──────────────────────────────────────────────────────────────────
dashboard:
  port: 8501
  auto_refresh_seconds: 300         # Dashboard auto-refreshes every 5 minutes
```

---

## 5. Module Specifications

### 5.1 `data/market.py`

**Purpose:** Fetch all price data via `yfinance`.

**Functions to implement:**

```python
def get_weekly_change(ticker: str) -> float:
    """
    Returns the % price change for ticker over the past 5 trading days.
    Used to calculate the weekly drop for dip trigger.
    Returns a negative float for a drop (e.g., -3.2 means 3.2% drop).
    """

def get_current_prices(tickers: list[str]) -> dict[str, float]:
    """
    Returns {ticker: current_price} for all given tickers.
    Uses yf.download() with period='1d', interval='1m' for latest price.
    """

def get_drawdown_from_52w_high(ticker: str) -> float:
    """
    Returns current % drawdown from the 52-week high.
    Used for recession trigger #2 (S&P 500 -20% from high).
    Formula: (current_price - 52w_high) / 52w_high * 100
    Returns a negative float.
    """

def get_price_history(ticker: str, period: str = "1y") -> pd.DataFrame:
    """
    Returns OHLCV DataFrame for charting in the dashboard.
    """

def get_spy_weekly_change() -> float:
    """
    Convenience wrapper — gets weekly % change for ^GSPC (S&P 500).
    This is the primary input for the dip trigger calculation.
    """
```

**Key notes:**
- Always handle `yfinance` rate limiting with a `time.sleep(0.5)` between batch requests
- Cache results for 15 minutes to avoid hammering the API
- If yfinance fails, log the error and use the last cached value

---

### 5.2 `data/macro.py`

**Purpose:** Fetch macroeconomic data from the FRED API.

**Functions to implement:**

```python
def get_unemployment_rate() -> tuple[float, str]:
    """
    Returns (latest_rate, release_date) from FRED series UNRATE.
    UNRATE is monthly — returns the most recent available reading.
    Example: (4.2, "2026-02-01")
    """

def get_yield_curve_spread() -> tuple[float, float, float]:
    """
    Returns (spread_10yr_minus_2yr, rate_10yr, rate_2yr).
    Positive spread = normal. Negative = inverted.
    Crossing from negative to positive = uninversion signal.
    Uses FRED series DGS10 and DGS2.
    """

def get_yield_curve_history(days: int = 365) -> pd.DataFrame:
    """
    Returns DataFrame of daily yield curve spread for charting.
    Columns: date, spread, rate_2yr, rate_10yr
    """

def check_yield_curve_uninversion() -> bool:
    """
    Returns True if the yield curve just uninverted (crossed from negative to positive
    within the last 30 days after being negative for 60+ days).
    This is the recession trigger — the uninversion, not the inversion.
    """
```

**FRED API setup note:** Requires a free API key from https://fred.stlouisfed.org/docs/api/api_key.html. Store in `config.yaml`, never in code.

---

### 5.3 `data/news.py`

**Purpose:** Fetch financial news from RSS feeds and NewsAPI.

**Functions to implement:**

```python
def fetch_rss_headlines(feeds: list[dict], hours: int = 24) -> list[dict]:
    """
    Fetches articles from RSS feed list within the last `hours`.
    Returns list of: {title, summary, url, source, published_at}
    Uses feedparser. Filters to articles published within lookback window.
    """

def fetch_newsapi_headlines(api_key: str, keywords: list[str], hours: int = 24) -> list[dict]:
    """
    Fetches top articles from NewsAPI for each keyword.
    Deduplicates by URL. Returns same structure as fetch_rss_headlines.
    Falls back gracefully if API key missing or rate limit hit.
    """

def get_all_headlines(config: dict) -> list[dict]:
    """
    Combines RSS + NewsAPI results. Deduplicates. Sorts by recency.
    Returns top N articles as defined in config.news.max_articles_per_run.
    """
```

---

### 5.4 `ai/analyzer.py`

**Purpose:** Use the Claude API to analyze news and score signal severity.

**Functions to implement:**

```python
def summarize_news(headlines: list[dict], api_key: str) -> str:
    """
    Sends up to 20 headlines to Claude claude-haiku-4-5-20251001 (fast + cheap).
    Returns a 3-5 sentence plain English summary of what's happening in markets
    that's relevant to this specific portfolio (energy, tech, macro).
    """

def score_signals(
    weekly_drop: float,
    unemployment: float,
    yield_curve_spread: float,
    drawdown_from_high: float,
    news_summary: str,
    api_key: str
) -> dict:
    """
    Sends all current signal values to Claude and asks it to:
    1. Confirm the dip trigger tier (1x / 1.5x / 2x / 2.5x)
    2. Count how many recession triggers are firing (0/1/2/3)
    3. Provide a 1-sentence action recommendation
    4. Rate overall market risk: LOW / MEDIUM / HIGH / CRITICAL

    Returns:
    {
        "dip_tier": "Minor dip",
        "multiplier": 1.5,
        "deploy_amount": 15000,
        "recession_triggers_firing": 1,
        "reserve_action": "Hold — only 1 of 3 triggers firing",
        "risk_level": "MEDIUM",
        "action": "Deploy $15,000 this week. Monitor unemployment closely.",
        "reasoning": "..."
    }
    """

def get_weekly_action_prompt(context: dict) -> str:
    """
    Builds the system prompt for Claude with full context:
    - Portfolio positions and phase
    - Current macro signals
    - News summary
    - Investment plan rules (dip tiers, recession triggers, reserve logic)
    Returns the formatted prompt string.
    """
```

**Claude API prompt guidelines:**
- Use `claude-haiku-4-5-20251001` for news summarization (fast, cheap, runs daily)
- Use `claude-sonnet-4-6` for the weekly action recommendation (more reasoning needed)
- System prompt must include the full investment plan rules so Claude can apply them correctly
- Keep prompts deterministic: set `temperature=0` for signal scoring
- Always parse responses as structured JSON using tool_use / structured output

---

### 5.5 `signals/dip_trigger.py`

**Purpose:** Calculate the dip trigger tier for this week.

```python
def calculate_dip_tier(weekly_drop_pct: float, config: dict) -> dict:
    """
    Given a weekly S&P 500 % change, returns the matching tier from config.
    weekly_drop_pct should be a positive number representing the drop magnitude.
    E.g., if S&P fell 3.2%, pass 3.2 (not -3.2).

    Returns:
    {
        "label": "Minor dip",
        "multiplier": 1.5,
        "weekly_drop_pct": 3.2,
        "base_amount": 10000,
        "deploy_amount": 15000,
        "phase": "Phase 2 — Balanced Growth"
    }
    """

def get_current_week_base(config: dict) -> int:
    """
    Returns the base weekly investment amount for the current plan week.
    Phase 1-3: $10,000. Phase 4: $5,000.
    Reads current_week from config or auto-calculates from start_date.
    """

def get_phase_allocations(current_week: int, config: dict) -> dict:
    """
    Returns {ticker: pct} allocation dict for the current phase.
    E.g., Phase 1: {VHT: 0.20, XLP: 0.18, BND: 0.18, GLD: 0.14, ...}
    """

PHASE_ALLOCATIONS = {
    "Phase 1 — Defensive Core": {
        "VHT": 0.20, "XLP": 0.18, "BND": 0.18, "GLD": 0.14,
        "EFA": 0.00, "VOO": 0.10, "XLE": 0.08, "XOM": 0.06,
        "QQQ": 0.00, "CVX": 0.04, "NVDA": 0.02
    },
    "Phase 2 — Balanced Growth": {
        "VHT": 0.15, "XLP": 0.12, "BND": 0.12, "GLD": 0.10,
        "EFA": 0.15, "VOO": 0.12, "XLE": 0.08, "XOM": 0.06,
        "QQQ": 0.05, "CVX": 0.03, "NVDA": 0.02
    },
    "Phase 3 — Opportunistic": {
        "VHT": 0.12, "XLP": 0.10, "BND": 0.10, "GLD": 0.10,
        "EFA": 0.15, "VOO": 0.12, "XLE": 0.08, "XOM": 0.06,
        "QQQ": 0.08, "CVX": 0.03, "NVDA": 0.06
    },
    "Phase 4 — 2027 Bridge": {
        "VHT": 0.10, "XLP": 0.10, "BND": 0.15, "GLD": 0.12,
        "EFA": 0.15, "VOO": 0.12, "XLE": 0.08, "XOM": 0.06,
        "QQQ": 0.08, "CVX": 0.03, "NVDA": 0.01
    }
}
```

---

### 5.6 `signals/recession.py`

**Purpose:** Evaluate the three recession triggers and reserve logic.

```python
def evaluate_recession_triggers(
    unemployment_rate: float,
    yield_curve_uninverted: bool,
    drawdown_pct: float,
    config: dict
) -> dict:
    """
    Evaluates each of the 3 triggers and returns status.

    Returns:
    {
        "triggers_firing": 2,
        "trigger_detail": {
            "unemployment": {"firing": True, "value": 5.1, "threshold": 4.8},
            "yield_curve":  {"firing": True,  "uninverted": True},
            "drawdown":     {"firing": False, "value": -14.2, "threshold": -20.0}
        },
        "reserve_action": "DEPLOY_HALF",   # HOLD | DEPLOY_HALF | DEPLOY_FULL | FOLD_INTO_PLAN
        "reserve_message": "2 of 3 triggers firing. Deploy $15,000 from reserve into BND and GLD.",
        "alert_level": "RED"               # GREEN | AMBER | RED
    }
    """

RESERVE_ACTIONS = {
    0: "HOLD",           # 0 triggers: reserve earns yield, no action
    1: "HOLD",           # 1 trigger: watch closely, still hold
    2: "DEPLOY_HALF",    # 2 triggers: deploy $15K into BND + GLD
    3: "DEPLOY_FULL"     # 3 triggers: deploy full $30K into VHT, BND, VOO
}
```

---

### 5.7 `data/db.py`

**Purpose:** SQLite storage for all historical data, alerts, and reports.

**Schema to create on first run:**

```sql
CREATE TABLE IF NOT EXISTS price_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    price REAL NOT NULL,
    captured_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS weekly_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    week_number INTEGER,
    report_date DATE,
    sp500_weekly_change REAL,
    dip_tier TEXT,
    multiplier REAL,
    deploy_amount REAL,
    recession_triggers_count INTEGER,
    reserve_action TEXT,
    risk_level TEXT,
    action_text TEXT,
    news_summary TEXT,
    full_report_json TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS macro_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    unemployment_rate REAL,
    yield_curve_spread REAL,
    sp500_drawdown_pct REAL,
    captured_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_type TEXT,    -- 'DIP_TRIGGER' | 'RECESSION_TRIGGER' | 'RESERVE_ACTION' | 'WEEKLY_REPORT'
    severity TEXT,      -- 'GREEN' | 'AMBER' | 'RED'
    title TEXT,
    message TEXT,
    acknowledged INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

**Functions to implement:**

```python
def init_db(db_path: str) -> None
def save_price_snapshot(ticker: str, price: float) -> None
def save_weekly_report(report: dict) -> None
def save_macro_snapshot(unemployment: float, yield_spread: float, drawdown: float) -> None
def save_alert(alert_type: str, severity: str, title: str, message: str) -> None
def get_latest_report() -> dict | None
def get_report_history(limit: int = 12) -> list[dict]
def get_alert_history(limit: int = 20) -> list[dict]
def get_price_history_from_db(ticker: str, days: int = 90) -> list[dict]
```

---

### 5.8 `reports/weekly.py`

**Purpose:** Assembles the full Monday morning action report.

```python
def generate_weekly_report(config: dict) -> dict:
    """
    Orchestrates all data fetching and analysis. Returns full report dict.
    Called every Monday at the configured time.

    Steps:
    1. Fetch spy weekly change → determine dip tier
    2. Fetch all ticker prices → save snapshots
    3. Fetch unemployment + yield curve → check recession triggers
    4. Fetch news headlines → summarize with Claude
    5. Score all signals with Claude
    6. Assemble report dict
    7. Save to DB
    8. Return report

    Report structure:
    {
        "generated_at": "2026-04-06T08:00:00",
        "week_number": 2,
        "phase": "Phase 1 — Defensive Core",
        "market": {
            "sp500_weekly_change": -3.2,
            "dip_tier": "Minor dip",
            "multiplier": 1.5,
            "base_amount": 10000,
            "deploy_amount": 15000
        },
        "macro": {
            "unemployment": 4.2,
            "yield_curve_spread": -0.3,
            "sp500_drawdown_from_high": -14.2,
            "triggers_firing": 1
        },
        "reserve": {
            "action": "HOLD",
            "message": "1 of 3 triggers firing. Hold reserve. Monitor unemployment."
        },
        "positions": {
            "VHT": {"price": 248.50, "deploy": 3000, "pct": 0.20},
            "XLP": {...},
            ...
        },
        "news_summary": "Iran peace talks remain stalled...",
        "risk_level": "MEDIUM",
        "action": "Deploy $15,000 this week across Phase 1 allocations.",
        "reasoning": "..."
    }
    """

def format_report_for_notification(report: dict) -> tuple[str, str]:
    """Returns (title, body) for the macOS notification."""

def format_report_for_display(report: dict) -> str:
    """Returns a clean text version for logging / email."""
```

---

### 5.9 `app/notifier.py`

**Purpose:** Send macOS native notifications.

```python
def send_notification(title: str, message: str, urgency: str = "normal") -> None:
    """
    Sends a macOS notification using osascript.
    urgency: "normal" | "critical" (critical ignores Do Not Disturb)

    Implementation:
    subprocess.run([
        'osascript', '-e',
        f'display notification "{message}" with title "{title}"'
    ])
    """

def send_weekly_alert(report: dict) -> None:
    """Formats and sends the Monday morning report notification."""

def send_recession_alert(trigger_count: int, message: str) -> None:
    """Sends a critical notification when recession triggers fire."""
```

---

### 5.10 `app/scheduler.py`

**Purpose:** Background thread that runs checks on schedule.

```python
def run_daily_check(config: dict) -> None:
    """
    Runs every weekday at 09:30 (market open):
    - Fetch all ticker prices → save to DB
    - Fetch latest macro data → check thresholds
    - If any signal crosses a threshold → send amber/red notification
    - Update menubar icon color
    """

def run_weekly_report(config: dict) -> None:
    """
    Runs every Monday at 08:00:
    - Generate full weekly report
    - Send macOS notification with action
    - Update dashboard data
    - Log to DB
    """

def start_scheduler(config: dict) -> None:
    """
    Uses the `schedule` library + a background thread.
    Runs run_daily_check() every weekday at 09:30.
    Runs run_weekly_report() every Monday at 08:00.
    Thread is daemonized so it dies with the main process.
    """
```

---

### 5.11 `app/menubar.py`

**Purpose:** The macOS menubar app using `rumps`.

**Menubar icon behavior:**
- 🟢 Green circle: All clear — deploying normally this week
- 🟡 Amber circle: Watch signals elevated — check dashboard
- 🔴 Red circle: Action required — recession trigger or crash alert

**Menu items:**
```
📊 This Week: Deploy $15,000 (1.5× — Minor Dip)    ← dynamic, updates weekly
─────────────────────────────────────────────────
Open Dashboard                                       ← opens Streamlit in browser
─────────────────────────────────────────────────
Market Status
  S&P 500 (Week): -3.2%
  Unemployment: 4.2%
  Yield Curve: -0.3%
  Recession Triggers: 1 of 3
─────────────────────────────────────────────────
Last Report: Monday Apr 6, 08:00
Run Check Now                                        ← manual trigger
─────────────────────────────────────────────────
Quit
```

**Implementation notes:**
- Use `rumps.App` as the base class
- Store latest report in a shared dict (thread-safe with `threading.Lock`)
- Update menu items after each scheduler run
- `Open Dashboard` launches Streamlit as a subprocess if not already running

---

### 5.12 `app/dashboard.py`

**Purpose:** Streamlit local web dashboard. Run as a subprocess from the menubar app.

**Pages / sections:**

**Page 1: This Week's Action**
- Large card showing: Deploy amount, multiplier, phase, risk level
- Color-coded border (green/amber/red) matching menubar
- Breakdown table: ticker | allocation % | $ amount to buy this week
- AI-generated action reasoning paragraph

**Page 2: Signal Monitor**
- Three recession trigger status cards (green/red each)
  - Unemployment: current % vs 4.8% threshold
  - Yield Curve: current spread, inversion history chart
  - S&P 500 Drawdown: % from 52-week high
- Dip trigger history: last 12 weeks as a bar chart (which tier fired each week)

**Page 3: Portfolio**
- Current prices for all plan positions + existing holdings
- Price charts (30-day) for each ticker using plotly
- Plan progress: weeks completed, capital deployed, weeks remaining

**Page 4: News & AI Summary**
- Today's news summary (Claude-generated)
- Raw headlines list with links
- Keywords that triggered each article

**Page 5: Report History**
- Table of last 12 weekly reports
- Charts: deploy amount per week, risk level over time

**Implementation notes:**
- Use `st.set_page_config(layout="wide")`
- Auto-refresh via `st.rerun()` with `time.sleep(config['dashboard']['auto_refresh_seconds'])`
- Read all data from SQLite — never call APIs directly from dashboard (scheduler does that)
- Use `st.cache_data(ttl=300)` for DB reads

---

## 6. Entry Point (`run.py`)

```python
"""
Single entry point. Run with: python run.py

On first run:
1. Checks all required API keys in config.yaml
2. Creates SQLite database with schema
3. Runs an immediate data check
4. Starts the background scheduler thread
5. Starts the Streamlit dashboard as a subprocess
6. Launches the rumps menubar app (this blocks — must be last)
"""
```

**Startup sequence:**
1. Load and validate `config.yaml`
2. `db.init_db()`
3. Run one immediate `daily_check()` to populate initial data
4. Start `scheduler` thread (daemon)
5. Start Streamlit as `subprocess.Popen(['streamlit', 'run', 'app/dashboard.py'])`
6. Call `menubar.app.run()` (blocking — this is the main thread)

---

## 7. `requirements.txt`

```
yfinance>=0.2.36
fredapi>=0.5.1
feedparser>=6.0.11
newsapi-python>=0.2.7
anthropic>=0.25.0
rumps>=0.4.0
streamlit>=1.33.0
plotly>=5.20.0
schedule>=1.2.1
pyyaml>=6.0.1
pandas>=2.2.0
requests>=2.31.0
```

---

## 8. Setup Instructions (generate as `README.md`)

1. **Clone / download the project**
2. **Install dependencies:** `pip install -r requirements.txt`
3. **Get free API keys:**
   - FRED: https://fred.stlouisfed.org/docs/api/api_key.html (instant, free)
   - NewsAPI: https://newsapi.org/register (instant, free, 100 req/day)
   - Anthropic: https://console.anthropic.com (requires account, ~$5 credit for months of use)
4. **Fill in `config.yaml`** with your API keys
5. **Run:** `python run.py`
6. The menubar icon appears. Dashboard opens at http://localhost:8501.
7. **Auto-start on login (optional):** Add a launchd plist or use macOS Login Items

---

## 9. Error Handling Requirements

- **yfinance down:** Use last cached DB price. Log warning. Do not crash.
- **FRED API down:** Use last cached macro values. Note in report "macro data stale."
- **NewsAPI rate limit:** Fall back to RSS only. Log warning.
- **Anthropic API down:** Skip AI summary. Use rule-based signal scoring as fallback.
- **Streamlit crash:** Log error. Menubar app continues. Show "Dashboard offline" in menu.
- **All errors:** Write to `monitor.log` in project root. Never show raw tracebacks to user.

---

## 10. Adaptive Plan Engine — Financial Profile Updates

This is a **core feature**, not optional. The user's investment plan must automatically recalibrate whenever they provide new financial information. The app learns and adjusts — triggers, allocations, deploy amounts, and phase structure all update to reflect the full picture.

### 10.1 What "Adaptive" Means

When the user shares new information (new account balance, new holding, change in income, change in risk tolerance), the app must:
1. Accept the new data through a structured input UI
2. Re-run the plan optimization logic (using Claude)
3. Propose updated config values
4. Ask the user to confirm before applying changes
5. Save the old config as a versioned backup
6. Apply the new config and regenerate the current week's report

### 10.2 Financial Profile (`profile.yaml`)

Create a separate `profile.yaml` alongside `config.yaml` to store the user's full financial picture. This file is the input to the adaptive engine.

```yaml
# profile.yaml — User's complete financial profile
# Update this file as your situation changes. The app re-optimizes automatically.

last_updated: "2026-03-27"

# ── Existing Portfolio ──────────────────────────────────────────────────────
existing_holdings:
  - account: "401k"
    estimated_value: 250000
    primary_exposure: "US Large Cap / S&P 500"
    notes: "Assumed ~70% equity, index funds"

  - account: "Brokerage (MSFT)"
    ticker: "MSFT"
    shares: null              # Optional: enter shares for exact value tracking
    estimated_value: 80000

  - account: "Robinhood"
    positions:
      - ticker: "TSLA"
        estimated_value: null   # Leave null = not tracked, just noted
      - ticker: "NVDA"
        estimated_value: null
      - ticker: "AMZN"
        estimated_value: null
      - ticker: "EPD"
        estimated_value: null
      - ticker: "SU"
        estimated_value: null
      - ticker: "STWD"
        estimated_value: null
      - ticker: "IVR"
        estimated_value: null
      - ticker: "B"
        estimated_value: null
      - ticker: "OWLT"
        estimated_value: null
    total_estimated_value: 35000

total_existing_portfolio: 365000

# ── Income & Liquidity ──────────────────────────────────────────────────────
monthly_income_after_tax: null        # Optional — used to validate weekly deploy amounts
monthly_expenses: null                # Optional
emergency_fund_months: null           # Optional — e.g., 6 means 6 months of expenses covered

# ── Risk Profile ────────────────────────────────────────────────────────────
risk_tolerance: "moderate-aggressive"   # conservative | moderate | moderate-aggressive | aggressive
investment_horizon_years: 10
primary_goal: "long-term wealth building"
recession_concern_level: "high"         # low | medium | high — affects recession reserve sizing

# ── Plan Capital ────────────────────────────────────────────────────────────
total_capital_to_deploy: 270000         # Over the 36-week plan
recession_reserve_amount: 30000         # Held in SGOV outside the weekly plan

# ── Concentration Limits ────────────────────────────────────────────────────
# The app will warn and adjust if any holding exceeds these limits
max_single_stock_pct: 15               # Max % of total portfolio in any one stock
max_sector_pct: 35                     # Max % of total portfolio in any one sector
max_tech_pct: 40                       # Specific tech cap given existing heavy exposure
```

### 10.3 Adaptive Engine Module (`signals/adaptive.py`)

```python
def analyze_profile_changes(
    old_profile: dict,
    new_profile: dict,
    current_config: dict,
    api_key: str
) -> dict:
    """
    Compares old and new profile. Identifies what changed.
    Sends changes to Claude with the current plan and asks for recommended
    config adjustments.

    Returns a proposed_changes dict:
    {
        "summary": "Your 401k grew by $20K. Tech concentration dropped to 62%...",
        "changes": [
            {
                "field": "plan.weekly_base_amount",
                "old_value": 10000,
                "new_value": 10000,
                "changed": False,
                "reason": "Weekly amount unchanged — 401k growth doesn't affect deploy rate"
            },
            {
                "field": "recession_triggers.unemployment.threshold",
                "old_value": 4.8,
                "new_value": 4.5,
                "changed": True,
                "reason": "Given higher recession concern, tighten unemployment threshold"
            },
            ...
        ],
        "allocation_changes": {
            "VHT": {"old": 0.20, "new": 0.18, "reason": "..."},
            ...
        },
        "concentration_warnings": [
            "MSFT is 21% of total portfolio — above your 15% single-stock limit. Consider trimming."
        ]
    }
    """

def apply_proposed_changes(proposed: dict, config: dict) -> dict:
    """
    Applies the proposed changes to the config dict.
    Returns the updated config (does not save to disk — caller does that).
    """

def backup_config(config_path: str) -> str:
    """
    Saves a timestamped backup of the current config before overwriting.
    E.g., config.yaml → config_backups/config_2026-03-27T08:00.yaml
    Returns the backup file path.
    """

def save_updated_config(new_config: dict, config_path: str) -> None:
    """Writes the updated config to disk after user confirmation."""
```

### 10.4 Dashboard: "Update My Financial Profile" Page

Add a dedicated page in the Streamlit dashboard for profile updates.

**UI layout:**

```
┌─────────────────────────────────────────────────────────────┐
│  📋  UPDATE YOUR FINANCIAL PROFILE                          │
│                                                             │
│  Tell me what's changed and I'll adjust the plan.          │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  Account / Holding          Current Value    New Value      │
│  ─────────────────────────────────────────────────────     │
│  401(k)                     $250,000         [        ]     │
│  MSFT (Brokerage)           $80,000          [        ]     │
│  Robinhood (total)          $35,000          [        ]     │
│  New holding to add:        [ticker]         [value  ]     │
│                                                             │
│  Weekly deploy amount       $10,000          [        ]     │
│  Recession reserve          $30,000          [        ]     │
│  Risk tolerance             Moderate-Agg     [dropdown]     │
│                                                             │
│  Anything else to tell me? (free text)                      │
│  [e.g., "I just paid off my mortgage" / "Got a raise"]     │
│  [                                              ]           │
│                                                             │
│  [ Analyze Changes ]                                        │
├─────────────────────────────────────────────────────────────┤
│  PROPOSED ADJUSTMENTS  (review before applying)             │
│                                                             │
│  ✅ Unemployment trigger: 4.8% → 4.5%                      │
│     Reason: Higher recession concern warrants tighter alert │
│                                                             │
│  ✅ VHT allocation: 20% → 22%                              │
│     Reason: 401k growth increases tech concentration...     │
│                                                             │
│  ⚠️  MSFT now 21% of portfolio — above 15% single-stock    │
│     limit. Consider not adding MSFT in this plan.          │
│                                                             │
│  [ Apply Changes ]    [ Dismiss — Keep Current Plan ]       │
└─────────────────────────────────────────────────────────────┘
```

**Behavior:**
- "Analyze Changes" calls `adaptive.analyze_profile_changes()` and shows proposed adjustments
- Each proposed change shows old value → new value + Claude's reasoning
- User can accept all, reject all, or edit individual fields before applying
- "Apply Changes" calls `backup_config()` then `save_updated_config()`
- Triggers an immediate regeneration of the current week's report with the new config
- Shows a success message: "Plan updated. Your Week 4 recommendation has been recalculated."

### 10.5 What Triggers a Plan Recalibration

The adaptive engine should prompt the user to update their profile when:
- The total portfolio value has likely changed by >10% (estimatable from price changes on tracked tickers)
- A new phase begins (e.g., entering Phase 2 — good time to re-check assumptions)
- A recession trigger fires (high-stakes moment — re-check risk tolerance)
- The user manually clicks "Update Profile" in the dashboard

The menubar "Update Profile" menu item should always be one click away.

### 10.6 Claude Prompt for Plan Recalibration

When calling Claude to analyze profile changes, include:
1. The full existing profile (all accounts, values, holdings)
2. The current plan config (phases, allocations, triggers)
3. The specific changes the user just entered
4. The investment principles this plan is built on (DCA, diversification, recession protection, no duplication with existing holdings)
5. Concentration limit rules from the profile

Ask Claude to:
- Identify which config values should change and by how much
- Explain each recommended change in plain English
- Flag any concentration warnings
- Note if the overall plan structure (phases, timeline) should change
- Confirm which values should stay the same and why

Use `claude-sonnet-4-6` for this — it requires careful reasoning about the whole portfolio picture.

---

## 11. Future Enhancements (do not build now, just note)

- Email digest via `smtplib` (weekly report sent to email)
- Brokerage integration via Alpaca API (auto-place buy orders — user must explicitly enable)
- Mobile push via Pushover API
- Portfolio value tracking (enter number of shares owned)
- Tax lot tracking (FIFO/LIFO for sell planning)
- Backtesting module (simulate the plan against historical data)

---

## 11. Key Design Principles

1. **Local-first.** All data stored on the user's machine. No cloud required after API calls.
2. **Read-only on markets.** This app never places trades. It only observes and recommends.
3. **Fail gracefully.** Every external API call has a fallback. The app never crashes on network failure.
4. **Rules from the plan.** All logic (tiers, triggers, allocations) comes from `config.yaml`, not hardcoded. The user can tune thresholds without touching code.
5. **One command to run.** `python run.py` starts everything. No complex setup.
6. **Claude does the thinking.** Data fetching is deterministic code. Interpretation and recommendation is Claude's job via the API.
