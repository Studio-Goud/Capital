"""Trading strategy: RSI-adjusted monthly DCA.

Instrumenten (Capital.com CFD epics):
  US500   — S&P 500 (70% van budget)
  NSDQ100 — NASDAQ 100 (30% van budget)

RSI-schaal (14 periodes, dagelijkse candles):
  RSI < 35  → +50% extra inleg  (dip, zwaar oversold)
  RSI 35-50 → standaard 100%   (normale markt)
  RSI 50-65 → 75% inleg        (licht overbought)
  RSI > 65  → 50% inleg        (overbought, conservatief)

Elke maand op dag 1 om 09:00 wordt de DCA automatisch uitgevoerd.
"""

import numpy as np
from typing import Tuple

INSTRUMENTS: dict[str, dict] = {
    "US500": {
        "name": "S&P 500",
        "weight": 0.70,
        "description": "500 grootste Amerikaanse bedrijven",
    },
    "NSDQ100": {
        "name": "NASDAQ 100",
        "weight": 0.30,
        "description": "Top 100 tech-aandelen",
    },
}


def calculate_rsi(closes: list[float], period: int = 14) -> float:
    """Berekent RSI op basis van sluitingsprijzen."""
    if len(closes) < period + 1:
        return 50.0  # neutraal als onvoldoende data

    arr = np.array(closes[-(period + 1):], dtype=float)
    deltas = np.diff(arr)
    gains = np.where(deltas > 0, deltas, 0.0)
    losses = np.where(deltas < 0, -deltas, 0.0)

    avg_gain = gains.mean()
    avg_loss = losses.mean()

    if avg_loss == 0:
        return 100.0

    rs = avg_gain / avg_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def get_allocation_factor(rsi: float) -> Tuple[float, str]:
    """Bepaal hoeveel van het maandbudget te investeren op basis van RSI."""
    if rsi < 35:
        return 1.5, f"DIP KANS — RSI {rsi} (oversold, +50% extra inleg)"
    elif rsi < 50:
        return 1.0, f"NORMAAL — RSI {rsi} (standaard DCA)"
    elif rsi < 65:
        return 0.75, f"VOORZICHTIG — RSI {rsi} (licht overbought, 75%)"
    else:
        return 0.50, f"AFWACHTEN — RSI {rsi} (overbought, halve inleg)"


def get_signal_label(rsi: float) -> Tuple[str, str]:
    """Geeft een leesbaar signaal-label en kleur terug."""
    if rsi < 35:
        return "STRONG BUY", "#22c55e"
    elif rsi < 50:
        return "BUY", "#86efac"
    elif rsi < 65:
        return "NEUTRAAL", "#f59e0b"
    else:
        return "VOORZICHTIG", "#ef4444"


def calculate_trade(epic: str, rsi: float, current_price: float, monthly_budget: float) -> dict:
    """Bereken de trade-parameters voor één instrument."""
    factor, reason = get_allocation_factor(rsi)
    instrument = INSTRUMENTS[epic]
    budget_eur = monthly_budget * instrument["weight"] * factor
    size = round(budget_eur / current_price, 6)

    return {
        "epic": epic,
        "name": instrument["name"],
        "direction": "BUY",
        "size": size,
        "budget_eur": round(budget_eur, 2),
        "rsi": rsi,
        "factor": factor,
        "reason": reason,
    }


def calculate_moving_average(closes: list[float], period: int) -> float:
    """Eenvoudige voortschrijdend gemiddelde."""
    if len(closes) < period:
        return closes[-1] if closes else 0.0
    return round(float(np.mean(closes[-period:])), 2)
