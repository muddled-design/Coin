"""Quick API key health check — run once to verify all keys work."""
import sys
from pathlib import Path
import yaml

config_path = Path(__file__).parent / "config.yaml"
with open(config_path) as f:
    config = yaml.safe_load(f)

keys = config.get("api_keys", {})
FRED_KEY = keys.get("fred", "")
NEWS_KEY = keys.get("news_api", "")
ANTHROPIC_KEY = keys.get("anthropic", "")

ok = "✅"
fail = "❌"

# ── FRED ──────────────────────────────────────────────────────────────────────
print("Checking FRED...", end=" ", flush=True)
try:
    from fredapi import Fred
    fred = Fred(api_key=FRED_KEY)
    series = fred.get_series("UNRATE").dropna()
    val = float(series.iloc[-1])
    date = series.index[-1].strftime("%Y-%m-%d")
    print(f"{ok}  Unemployment: {val}% (as of {date})")
except Exception as e:
    print(f"{fail}  {e}")

# ── yfinance (no key needed, but confirm it works) ────────────────────────────
print("Checking yfinance...", end=" ", flush=True)
try:
    import yfinance as yf
    data = yf.download("^GSPC", period="5d", interval="1d", progress=False, auto_adjust=True)
    if data.empty:
        print(f"{fail}  No data returned")
    else:
        close = data["Close"].dropna()
        if hasattr(close, "columns"):  # 1-column DataFrame on recent yfinance
            close = close.iloc[:, 0]
        price = float(close.iloc[-1])
        print(f"{ok}  S&P 500 last close: ${price:,.2f}")
except Exception as e:
    print(f"{fail}  {e}")

# ── NewsAPI ───────────────────────────────────────────────────────────────────
print("Checking NewsAPI...", end=" ", flush=True)
try:
    from newsapi import NewsApiClient
    client = NewsApiClient(api_key=NEWS_KEY)
    result = client.get_top_headlines(category="business", language="en", page_size=1)
    if result.get("status") == "ok":
        count = result.get("totalResults", 0)
        print(f"{ok}  {count} business headlines available")
    else:
        print(f"{fail}  Status: {result.get('status')} — {result.get('message', '')}")
except Exception as e:
    print(f"{fail}  {e}")

# ── Anthropic ─────────────────────────────────────────────────────────────────
print("Checking Anthropic...", end=" ", flush=True)
try:
    import anthropic
    client = anthropic.Anthropic(api_key=ANTHROPIC_KEY)
    msg = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=16,
        messages=[{"role": "user", "content": "Reply with just: OK"}],
    )
    reply = msg.content[0].text.strip()
    print(f"{ok}  Response: {reply}")
except Exception as e:
    print(f"{fail}  {e}")
