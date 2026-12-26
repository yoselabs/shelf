from __future__ import annotations

import sys
from pathlib import Path

from any_work import Work

work = Work(Path(sys.argv[1]), Path(sys.argv[2]))
claimed = work.claim()
print(f"CLAIMED {claimed.key}" if claimed else "NONE", flush=True)
sys.stdin.read()
