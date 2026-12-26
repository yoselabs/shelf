from typing import Literal

from any_agent._json import record


@record
class AttemptProblem:
    stage: Literal["execute", "summary", "answer", "export", "transcript", "cleanup", "persist"]
    error: Exception
