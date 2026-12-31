from __future__ import annotations


class ProofError(Exception):
    pass


class GitError(ProofError):
    pass


class EvidenceError(ProofError):
    pass
