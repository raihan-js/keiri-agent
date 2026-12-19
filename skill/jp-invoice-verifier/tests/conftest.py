"""Make the skill's scripts importable. Run the skill's tests on their own:  python -m pytest skill/jp-invoice-verifier/tests"""
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(SKILL / "scripts"))
