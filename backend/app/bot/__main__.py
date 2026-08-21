"""Точка входа: python -m app.bot (long polling)."""
import asyncio

from app.bot import run_polling

if __name__ == "__main__":
    asyncio.run(run_polling())
