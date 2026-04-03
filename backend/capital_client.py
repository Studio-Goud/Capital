"""Capital.com REST API client.

Docs: https://open-api.capital.com/
Demo: https://demo-api-capital.backend-capital.com
Live: https://api-capital.backend-capital.com

Authentication flow:
  1. POST /api/v1/session  →  response headers: CST + X-SECURITY-TOKEN
  2. Include both headers in every subsequent request
  3. Session expires after 10 min inactivity — auto-refreshed here
"""

import time
import logging
import requests
from typing import Optional

logger = logging.getLogger(__name__)

LIVE_URL = "https://api-capital.backend-capital.com"
DEMO_URL = "https://demo-api-capital.backend-capital.com"


class CapitalClient:
    def __init__(self, api_key: str, identifier: str, password: str, demo: bool = True):
        self.api_key = api_key
        self.identifier = identifier
        self.password = password
        self.base_url = DEMO_URL if demo else LIVE_URL
        self.cst: Optional[str] = None
        self.security_token: Optional[str] = None
        self._session_expiry: float = 0

    # ------------------------------------------------------------------ auth

    def _auth_headers(self) -> dict:
        return {
            "X-CAP-API-KEY": self.api_key,
            "Content-Type": "application/json",
        }

    def _headers(self) -> dict:
        return {
            "X-CAP-API-KEY": self.api_key,
            "CST": self.cst or "",
            "X-SECURITY-TOKEN": self.security_token or "",
            "Content-Type": "application/json",
        }

    def authenticate(self) -> None:
        """Create a new session and store tokens."""
        resp = requests.post(
            f"{self.base_url}/api/v1/session",
            headers=self._auth_headers(),
            json={"identifier": self.identifier, "password": self.password},
            timeout=15,
        )
        resp.raise_for_status()
        self.cst = resp.headers.get("CST")
        self.security_token = resp.headers.get("X-SECURITY-TOKEN")
        # Refresh before 10-min expiry window
        self._session_expiry = time.time() + 570
        logger.info("Capital.com session authenticated.")

    def _ensure_session(self) -> None:
        if not self.cst or time.time() > self._session_expiry:
            self.authenticate()

    # --------------------------------------------------------------- http helpers

    def get(self, path: str, params: dict = None) -> dict:
        self._ensure_session()
        resp = requests.get(
            f"{self.base_url}{path}",
            headers=self._headers(),
            params=params,
            timeout=15,
        )
        resp.raise_for_status()
        return resp.json()

    def post(self, path: str, body: dict) -> dict:
        self._ensure_session()
        resp = requests.post(
            f"{self.base_url}{path}",
            headers=self._headers(),
            json=body,
            timeout=15,
        )
        resp.raise_for_status()
        return resp.json()

    def delete(self, path: str) -> dict:
        self._ensure_session()
        resp = requests.delete(
            f"{self.base_url}{path}",
            headers=self._headers(),
            timeout=15,
        )
        resp.raise_for_status()
        return resp.json()

    # --------------------------------------------------------------- account

    def get_accounts(self) -> list:
        data = self.get("/api/v1/accounts")
        return data.get("accounts", [])

    def get_account_balance(self) -> dict:
        """Returns balance dict with keys: balance, deposit, pnl, available."""
        accounts = self.get_accounts()
        if not accounts:
            return {}
        return accounts[0].get("balance", {})

    # --------------------------------------------------------------- positions

    def get_positions(self) -> list:
        data = self.get("/api/v1/positions")
        return data.get("positions", [])

    def open_position(
        self,
        epic: str,
        direction: str,
        size: float,
        stop_loss: Optional[float] = None,
        take_profit: Optional[float] = None,
    ) -> dict:
        body = {
            "epic": epic,
            "direction": direction,
            "size": str(size),
            "guaranteedStop": False,
            "trailingStop": False,
        }
        if stop_loss:
            body["stopLevel"] = stop_loss
        if take_profit:
            body["profitLevel"] = take_profit
        return self.post("/api/v1/positions", body)

    def close_position(self, deal_id: str) -> dict:
        return self.delete(f"/api/v1/positions/{deal_id}")

    # --------------------------------------------------------------- market data

    def get_prices(self, epic: str, resolution: str = "DAY", max_points: int = 100) -> dict:
        """Get OHLC candlestick data.
        resolution: MINUTE, MINUTE_5, MINUTE_15, MINUTE_30, HOUR, HOUR_4, DAY, WEEK
        """
        return self.get(
            f"/api/v1/prices/{epic}",
            params={"resolution": resolution, "max": max_points},
        )

    def search_markets(self, term: str, limit: int = 5) -> list:
        data = self.get("/api/v1/markets", params={"searchTerm": term, "limit": limit})
        return data.get("markets", [])

    def get_market_details(self, epic: str) -> dict:
        return self.get(f"/api/v1/markets/{epic}")

    # --------------------------------------------------------------- history

    def get_activity_history(self, from_date: str = None, to_date: str = None) -> list:
        """from_date / to_date format: 2024-01-01T00:00:00"""
        params = {}
        if from_date:
            params["from"] = from_date
        if to_date:
            params["to"] = to_date
        data = self.get("/api/v1/history/activity", params=params)
        return data.get("activities", [])
