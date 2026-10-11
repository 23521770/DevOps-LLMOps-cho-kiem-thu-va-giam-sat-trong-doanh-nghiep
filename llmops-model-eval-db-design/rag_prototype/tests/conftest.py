"""Cho phép kiểm thử package và CLI mà không cần cài package editable."""
import sys
from pathlib import Path

PROTOTYPE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROTOTYPE_DIR.parent))
sys.path.insert(0, str(PROTOTYPE_DIR))
