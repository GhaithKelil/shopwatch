# ShopWatch

[![CI](https://github.com/GhaithKelil/shopwatch/actions/workflows/ci.yml/badge.svg)](https://github.com/GhaithKelil/shopwatch/actions/workflows/ci.yml)

I sell on Etsy, and it is easy to miss a late order or a missing tracking number. So I made ShopWatch. It gets my orders from Etsy, looks for problems and tells me about them on Telegram and on a small dashboard.

It also has an AI agent that looks into a problem and suggests what to do.

Made with Python, FastAPI, SQLite, Docker, the Etsy API and the Gemini API.

## What it finds

- Paid orders that are not shipped after 3 days
- Orders that are not paid after 24 hours
- Shipped orders with no tracking number
- Orders shipped over 14 days ago that cannot be followed
- Too many refunds in the last 30 days (over 10%)
- The same buyer ordering 3 or more times in 24 hours
- No working sync with Etsy in the last 2 hours

You get each alert once. It closes by itself when the problem is fixed.

## How it works

```mermaid
flowchart LR
    A[Etsy orders] --> B[(SQLite)]
    B --> C[Rules find problems]
    C --> D[Telegram]
    C --> E[Dashboard]
    E --> F[AI agent suggests a next step]
    F --> G[You approve or reject]
```

`scheduler.py` gets the orders and checks the rules every 15 minutes. `app.py` runs the dashboard.

## Try it with made-up orders

You do not need an Etsy shop for this. You need Python 3.11 or newer.

```bash
git clone https://github.com/GhaithKelil/shopwatch.git
cd shopwatch
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python demo.py
```

Make a file called `.env` with these two lines. You can get a free key from [Google AI Studio](https://aistudio.google.com/apikey).

```
GEMINI_API_KEY=your-key
DB_PATH=data/demo.db
```

Start the dashboard and open http://localhost:8000

```bash
uvicorn app:app --port 8000
```

Click **Ask AI** on any alert. Everything else works without the key too.

## The AI agent

The rules can say that an order is late, but not why. The agent tries to find out. It can look at the order, the buyer's other orders, refunds and the Etsy sync. Gemini decides what to look at, and then it suggests one next step.

It can only read data. It never sends messages or changes orders, and I decide what to do. It only works with made-up orders, so no customer data goes to the AI.

I tested it with 20 made-up cases (`python score_agent.py`):

| | Right answers |
| :--- | :--- |
| AI agent (`gemini-3.8-flash`) | 20 of 20, in two runs |
| Same answer every time for each rule, no AI | 11 of 20 |

The cases are small and I know the right answers, so real orders would be harder.

## Use it with your own Etsy shop

1. Copy `.env.example` to `.env` and write your shop name in `SHOP_NAMES`. Remove the `DB_PATH` line if you tried the demo.
2. Make an app on [Etsy's developer page](https://www.etsy.com/developers/your-apps). Add `http://localhost:3003/callback` as the redirect URI.
3. Put the app's keys in `.env` as `ETSY_KEYSTRING` and `ETSY_SHARED_SECRET`.
4. Log in with `python auth.py yourshop` and test it with `python check_etsy.py yourshop`.
5. Run `python scheduler.py` to start checking orders, and `uvicorn app:app --port 8000` in another terminal for the dashboard.

No API access yet? Download your orders as a CSV file from Etsy and save it as `orders_yourshop.csv` in this folder.

**Telegram:** make a bot with @BotFather and put `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env`.

**Docker:** put your `tokens_*.json` files in a folder called `tokens` and run `docker compose up -d --build`.

## Keep it safe

The dashboard has no login and shows buyer names and addresses, so do not put it on the open internet. Never share `.env`, the `tokens_*.json` files or your order files. Git ignores them.

## Tests

```bash
python -m pytest tests/
```

The tests use made-up orders and no internet. They also run on GitHub after every push to main.

If something breaks, see [RUNBOOK.md](RUNBOOK.md). The API docs are at `/docs` when the dashboard is running.

## License

MIT
