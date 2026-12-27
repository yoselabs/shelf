import dataclasses
import enum

from any_agent._json import Json, record
from any_agent.protocol import Harness, LaunchInputs

PARK_TOOL = "AskUserQuestion"


class Support(enum.StrEnum):
    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"


@record
class HoldCapability:
    kind: str
    park: Support
    resume: Support
    signal: str
    resume_flag: str
    evidence: str


CAPABILITIES: dict[str, HoldCapability] = {
    "claude": HoldCapability(
        kind="claude",
        park=Support.SUPPORTED,
        resume=Support.SUPPORTED,
        signal=f"Denied(tool={PARK_TOOL!r}) from the result's permission_denials; input.questions holds the question",
        resume_flag="--resume <session_id>",
        evidence="resume flag read from claude 2.1.358 --help; the parked stream is synthetic, no model call made",
    ),
    "codex": HoldCapability(
        kind="codex",
        park=Support.UNKNOWN,
        resume=Support.SUPPORTED,
        signal="none: exec has no ask tool; a declined escalation is Denied(tool='Bash'), not a question",
        resume_flag="exec resume <session_id> <prompt>",
        evidence="resume read from codex-cli 0.177.3 exec resume --help; no parked question observed",
    ),
    "opencode": HoldCapability(
        kind="opencode",
        park=Support.UNKNOWN,
        resume=Support.SUPPORTED,
        signal="none known: a refused tool is Denied; no question event is parsed",
        resume_flag="--session <session_id>",
        evidence="resume read from opencode 1.19.4 run --help; no parked question observed",
    ),
    "pi": HoldCapability(
        kind="pi",
        park=Support.UNSUPPORTED,
        resume=Support.SUPPORTED,
        signal="none: pi 1.10.0 has no ask-the-user tool or event in its JSON stream",
        resume_flag="--session <session_id>",
        evidence="resume read from pi 1.10.0 --help; the golden stream carries no question event",
    ),
}


def capability(kind: str) -> HoldCapability:
    return CAPABILITIES.get(kind) or HoldCapability(
        kind=kind, park=Support.UNKNOWN, resume=Support.UNKNOWN, signal="none", resume_flag="", evidence="harness not probed"
    )


@record
class Hold:
    kind: str
    ref: str
    tool: str
    question: dict[str, Json]

    def resume_inputs(self, base: LaunchInputs, answer: str) -> LaunchInputs:
        return dataclasses.replace(base, resume=self.ref, prompt=answer, session="")


def parked(harness: Harness, ref: str | None) -> Hold | None:
    if capability(harness.kind).park is not Support.SUPPORTED or not ref:
        return None
    asks = [d for d in harness.evidence.denials if d.tool == PARK_TOOL]
    return Hold(kind=harness.kind, ref=ref, tool=PARK_TOOL, question=asks[0].input) if asks else None
