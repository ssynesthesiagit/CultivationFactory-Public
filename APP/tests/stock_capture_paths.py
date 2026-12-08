"""Shared path constant for stock-capture helpers, without the Git reader.

APP is the only thing in wall_height_stock_capture that a caller needs when it
builds its own synthetic Git tree; keeping it here means such a caller does not
reach the history-reading module.
"""
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
