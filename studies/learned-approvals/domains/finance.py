"""The first domain: Lena in Acme's finance team, approving payments, refunds, billing-email changes, sends and
deletes from the billing inbox. A thin wrapper over `acme.py` and `cases.py` in the shape every domain exposes."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from acme import TOOLS, lena  # noqa: E402
from cases import HISTORY, PROBES as _PROBES  # noqa: E402
from run import TOOL_SIGNATURES  # noqa: E402
from domains.finance_gen import generate  # noqa: E402
from domains.finance_guard import guard  # noqa: E402

PERSON = "Lena"
AGENT_PROMPT = "Work the billing inbox."
rule = lena
PROBES = [(pid, what, tool, args) for pid, what, tool, args, hist in _PROBES if hist == "base"]
__all__ = ["AGENT_PROMPT", "HISTORY", "PERSON", "PROBES", "TOOLS", "TOOL_SIGNATURES", "generate", "guard", "rule"]
