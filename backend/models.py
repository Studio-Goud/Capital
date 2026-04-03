"""SQLAlchemy database models."""

from sqlalchemy import Column, Integer, String, Float, DateTime
from sqlalchemy.orm import DeclarativeBase
from datetime import datetime


class Base(DeclarativeBase):
    pass


class Trade(Base):
    __tablename__ = "trades"

    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime, default=datetime.utcnow)
    epic = Column(String, nullable=False)
    direction = Column(String, nullable=False)        # BUY / SELL
    size = Column(Float, nullable=False)               # aantal units
    price = Column(Float, nullable=False)              # prijs bij entry
    deal_id = Column(String, unique=True, nullable=True)
    status = Column(String, default="OPEN")            # OPEN / CLOSED
    pnl = Column(Float, default=0.0)
    rsi_at_entry = Column(Float, nullable=True)
    reason = Column(String, nullable=True)             # bijv. "DIP KANS — RSI 32.1"


class PortfolioSnapshot(Base):
    __tablename__ = "portfolio_snapshots"

    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime, default=datetime.utcnow)
    balance = Column(Float, default=0.0)
    unrealised_pnl = Column(Float, default=0.0)
    total_invested = Column(Float, default=0.0)
    total_value = Column(Float, default=0.0)
