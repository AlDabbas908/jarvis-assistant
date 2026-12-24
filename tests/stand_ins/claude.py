"""Stands in for Claude Code in live_start.py: the tests' own fake, which only says good evening."""
import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).resolve().parent.parent / "fake_claude.py"), run_name="__main__")
