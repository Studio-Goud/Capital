"""Startpunt voor de Trading Bot.
Gebruik: python run.py
Dashboard: http://localhost:8000
"""

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "backend.main:app",
        host="0.0.0.0",
        port=8000,
        reload=False,
    )
