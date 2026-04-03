"""FastAPI backend — Trading Bot Dashboard.

Endpoints:
  GET  /                  → Dashboard HTML
  GET  /api/status        → Account saldo & verbindingsstatus
  GET  /api/signals       → RSI signalen per instrument
  GET  /api/trades        → Trade geschiedenis
  GET  /api/portfolio     → Portfolio snapshots (voor grafiek)
  POST /api/run-now       → Handmatig DCA triggeren
  GET  /api/next-trade    → Wanneer is de volgende automatische DCA?
"""

import os
import json
import logging
from datetime import datetime, timezone
from contextlib import asynccontextmanager

from fastapi import FastAPI, Depends, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from .capital_client import CapitalClient
from .database import init_db, get_db, SessionLocal
from .models import Trade, PortfolioSnapshot
from .strategy import (
    calculate_rsi,
    calculate_trade,
    calculate_moving_average,
    get_signal_label,
    INSTRUMENTS,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

# ------------------------------------------------------------------ config

_HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(_HERE, "..", "config.json")
FRONTEND_DIR = os.path.join(_HERE, "..", "frontend")


def load_config() -> dict:
    if not os.path.exists(CONFIG_PATH):
        raise FileNotFoundError(
            f"config.json niet gevonden op {CONFIG_PATH}\n"
            "Kopieer config.example.json naar config.json en vul je gegevens in."
        )
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return json.load(f)


config = load_config()

client = CapitalClient(
    api_key=config["capital_api_key"],
    identifier=config["capital_identifier"],
    password=config["capital_password"],
    demo=config.get("demo_mode", True),
)

MONTHLY_BUDGET: float = float(config.get("monthly_budget_eur", 100.0))

# ------------------------------------------------------------------ core logic

def run_monthly_dca() -> list[dict]:
    """Analyseer markt en plaats DCA-orders voor alle instrumenten."""
    logger.info("=== Maandelijkse DCA gestart ===")
    results = []
    db = SessionLocal()
    try:
        for epic in INSTRUMENTS:
            try:
                prices_data = client.get_prices(epic, resolution="DAY", max_points=60)
                candles = prices_data.get("prices", [])

                if not candles:
                    logger.warning(f"Geen prijsdata voor {epic}")
                    continue

                closes = [c["closePrice"]["bid"] for c in candles]
                current_price = closes[-1]
                rsi = calculate_rsi(closes)

                trade_params = calculate_trade(epic, rsi, current_price, MONTHLY_BUDGET)
                logger.info(f"Trade: {epic} | size={trade_params['size']} | reden={trade_params['reason']}")

                result = client.open_position(epic, "BUY", trade_params["size"])
                deal_id = result.get("dealReference") or result.get("dealId", "")

                db_trade = Trade(
                    epic=epic,
                    direction="BUY",
                    size=trade_params["size"],
                    price=current_price,
                    deal_id=deal_id,
                    status="OPEN",
                    rsi_at_entry=rsi,
                    reason=trade_params["reason"],
                )
                db.add(db_trade)
                db.commit()

                results.append({
                    "epic": epic,
                    "name": INSTRUMENTS[epic]["name"],
                    "size": trade_params["size"],
                    "budget_eur": trade_params["budget_eur"],
                    "rsi": rsi,
                    "reason": trade_params["reason"],
                    "deal_id": deal_id,
                    "success": True,
                })

            except Exception as e:
                logger.error(f"Fout bij trade {epic}: {e}")
                db.rollback()
                results.append({"epic": epic, "success": False, "error": str(e)})

    finally:
        db.close()

    logger.info(f"=== DCA afgerond: {len(results)} instrumenten verwerkt ===")
    return results


def take_snapshot() -> None:
    """Sla portfolio-snapshot op in de database."""
    db = SessionLocal()
    try:
        balance_data = client.get_account_balance()
        balance = balance_data.get("balance", 0.0)
        pnl = balance_data.get("pnl", 0.0)

        open_trades = db.query(Trade).filter(Trade.status == "OPEN").all()
        total_invested = sum(t.size * t.price for t in open_trades)

        snapshot = PortfolioSnapshot(
            balance=balance,
            unrealised_pnl=pnl,
            total_invested=total_invested,
            total_value=balance + pnl,
        )
        db.add(snapshot)
        db.commit()
        logger.info(f"Snapshot: balance={balance}, pnl={pnl}, invested={total_invested:.2f}")

    except Exception as e:
        logger.error(f"Snapshot fout: {e}")
        db.rollback()
    finally:
        db.close()


# ------------------------------------------------------------------ scheduler

scheduler = BackgroundScheduler(timezone="Europe/Amsterdam")


def setup_scheduler() -> None:
    # Maandelijkse DCA: 1e van de maand om 09:00
    scheduler.add_job(
        run_monthly_dca,
        CronTrigger(day=1, hour=9, minute=0),
        id="monthly_dca",
        name="Maandelijkse DCA",
        replace_existing=True,
    )
    # Portfolio snapshot elk uur
    scheduler.add_job(
        take_snapshot,
        CronTrigger(minute=0),
        id="hourly_snapshot",
        name="Uurlijkse snapshot",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("Scheduler gestart.")


# ------------------------------------------------------------------ app lifecycle

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    setup_scheduler()
    logger.info(f"Trading Bot gestart | demo_mode={config.get('demo_mode', True)}")
    yield
    scheduler.shutdown()
    logger.info("Trading Bot gestopt.")


app = FastAPI(title="Trading Bot", version="1.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


# ------------------------------------------------------------------ routes

@app.get("/", include_in_schema=False)
def root():
    return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))


@app.get("/api/status")
def get_status():
    try:
        balance_data = client.get_account_balance()
        return {
            "online": True,
            "demo_mode": config.get("demo_mode", True),
            "balance": round(balance_data.get("balance", 0.0), 2),
            "pnl": round(balance_data.get("pnl", 0.0), 2),
            "available": round(balance_data.get("available", 0.0), 2),
            "deposit": round(balance_data.get("deposit", 0.0), 2),
        }
    except Exception as e:
        logger.error(f"Status fout: {e}")
        return {"online": False, "error": str(e)}


@app.get("/api/signals")
def get_signals():
    signals = []
    for epic, info in INSTRUMENTS.items():
        try:
            prices_data = client.get_prices(epic, resolution="DAY", max_points=60)
            candles = prices_data.get("prices", [])
            closes = [c["closePrice"]["bid"] for c in candles]

            if not closes:
                raise ValueError("Geen prijsdata beschikbaar")

            rsi = calculate_rsi(closes)
            ma50 = calculate_moving_average(closes, 50)
            ma20 = calculate_moving_average(closes, 20)
            current_price = closes[-1]
            label, color = get_signal_label(rsi)

            # Trend: prijs boven of onder MA50
            trend = "UPTREND" if current_price > ma50 else "DOWNTREND"
            trend_color = "#22c55e" if trend == "UPTREND" else "#ef4444"

            signals.append({
                "epic": epic,
                "name": info["name"],
                "description": info["description"],
                "weight": info["weight"],
                "rsi": rsi,
                "current_price": round(current_price, 2),
                "ma20": ma20,
                "ma50": ma50,
                "signal": label,
                "signal_color": color,
                "trend": trend,
                "trend_color": trend_color,
                "price_history": [round(p, 2) for p in closes[-30:]],
            })

        except Exception as e:
            logger.error(f"Signaal fout {epic}: {e}")
            signals.append({
                "epic": epic,
                "name": info["name"],
                "error": str(e),
            })

    return signals


@app.get("/api/trades")
def get_trades(db: Session = Depends(get_db), limit: int = 50):
    trades = (
        db.query(Trade)
        .order_by(Trade.timestamp.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": t.id,
            "timestamp": t.timestamp.isoformat(),
            "epic": t.epic,
            "direction": t.direction,
            "size": t.size,
            "price": round(t.price, 2),
            "value_eur": round(t.size * t.price, 2),
            "pnl": round(t.pnl, 2),
            "rsi": t.rsi_at_entry,
            "reason": t.reason,
            "status": t.status,
            "deal_id": t.deal_id,
        }
        for t in trades
    ]


@app.get("/api/portfolio")
def get_portfolio(db: Session = Depends(get_db)):
    # Laatste 7 dagen aan uur-snapshots (168 punten)
    snapshots = (
        db.query(PortfolioSnapshot)
        .order_by(PortfolioSnapshot.timestamp.asc())
        .limit(168)
        .all()
    )
    return [
        {
            "timestamp": s.timestamp.isoformat(),
            "balance": round(s.balance, 2),
            "pnl": round(s.unrealised_pnl, 2),
            "invested": round(s.total_invested, 2),
            "value": round(s.total_value, 2),
        }
        for s in snapshots
    ]


@app.get("/api/next-trade")
def get_next_trade():
    job = scheduler.get_job("monthly_dca")
    if not job or not job.next_run_time:
        return {"next_run": None}
    return {"next_run": job.next_run_time.isoformat()}


@app.post("/api/run-now")
def trigger_dca_now():
    """Handmatig de DCA triggeren (handig voor testen)."""
    try:
        results = run_monthly_dca()
        return {"success": True, "results": results}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
