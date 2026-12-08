#!/usr/bin/env python3
"""Kept so existing commands keep working: the code is tars/firefox_prefs.py."""
import runpy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
runpy.run_module("tars.firefox_prefs", run_name="__main__")
