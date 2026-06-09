"""Confidence Gate — escalation logic."""
from dataclasses import dataclass
from core.classifier import Intent, Tier


@dataclass
class GateResult:
    approved:   bool
    escalate:   bool
    flag:       bool    # flag for teacher review
    confidence: float


class ConfidenceGate:
    HIGH   = 0.85
    MEDIUM = 0.60

    def evaluate(self, intent: Intent) -> GateResult:
        c = intent.confidence
        if c >= self.HIGH:
            return GateResult(True,  False, False, c)
        if c >= self.MEDIUM:
            return GateResult(True,  False, True,  c)   # execute + flag
        return GateResult(False, True,  True,  c)        # escalate to LLM
