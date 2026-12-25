"""Daoheart: the computer's fighters choose in character (controller.py is the way in)."""
import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # numpy reads it when it is first imported. The sums are small: sixteen threads only wait for each other, and on a busy computer one choice took most of a second

from .controller import DaoheartController

__all__ = ["DaoheartController"]
