"""Safe evaluator (explicit operator allowlist, operation budget, three-valued logic),
temporal state manager and fault-action interpreter. No eval/exec, no getattr, no calls."""
import math
import operator
from dataclasses import dataclass

from . import ast as A
from .errors import EvaluationLimitError

MAX_EVAL_OPS = 500
_ARITH = {"+": operator.add, "-": operator.sub, "*": operator.mul}
_CMP = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge,
        "==": operator.eq, "!=": operator.ne}


def _clean(v):
    if isinstance(v, float) and not math.isfinite(v):
        return None
    return v


class Evaluator:
    """Returns True/False/None (None = unknown because an input was missing or invalid)."""

    def __init__(self, max_ops: int = MAX_EVAL_OPS):
        self.max_ops, self.ops = max_ops, 0

    def _tick(self):
        self.ops += 1
        if self.ops > self.max_ops:
            raise EvaluationLimitError(f"evaluation exceeded {self.max_ops} operations")

    def eval(self, n, ctx: dict):
        self._tick()
        if isinstance(n, (A.Num, A.Str, A.Bool)):
            return n.value
        if isinstance(n, A.Ident):
            return _clean(ctx.get(n.name))
        if isinstance(n, A.Unary):
            v = self.eval(n.operand, ctx)
            if v is None:
                return None
            return (not v) if n.op == "NOT" else -v
        if isinstance(n, A.Binary):
            op = n.op
            if op == "AND":                       # Kleene logic with short circuit
                l = self.eval(n.left, ctx)
                if l is False: return False
                r = self.eval(n.right, ctx)
                if r is False: return False
                return None if (l is None or r is None) else True
            if op == "OR":
                l = self.eval(n.left, ctx)
                if l is True: return True
                r = self.eval(n.right, ctx)
                if r is True: return True
                return None if (l is None or r is None) else False
            l, r = self.eval(n.left, ctx), self.eval(n.right, ctx)
            if l is None or r is None:
                return None
            if op in _CMP:
                return _CMP[op](l, r)
            if op in _ARITH:
                return _ARITH[op](l, r)
            if op in ("/", "%"):
                if r == 0:
                    return None
                return l / r if op == "/" else math.fmod(l, r)
        raise EvaluationLimitError(f"operator not in allowlist: {type(n).__name__}")


def evaluate_condition(rule: A.Rule, ctx: dict, max_ops: int = MAX_EVAL_OPS) -> bool | None:
    v = Evaluator(max_ops).eval(rule.condition, ctx)
    return v if isinstance(v, bool) else (None if v is None else bool(v))


@dataclass
class TemporalState:
    """Persistence (FOR), debounce (clear_after_sec) and gap handling for one rule on one pole.

    The condition must be continuously TRUE for for_sec of sample time. An unknown (None) value or a gap
    longer than max_gap_sec restarts the clock: we never assume the condition held across missing data.
    Once active it stays active until the condition has been FALSE for clear_after_sec (hysteresis)."""
    for_sec: float
    clear_after_sec: float = 0.0
    max_gap_sec: float = 300.0
    true_since: float | None = None
    false_since: float | None = None
    last_t: float | None = None
    active: bool = False
    started_at: float | None = None

    def update(self, t: float, cond: bool | None) -> str | None:
        if self.last_t is not None and t - self.last_t > self.max_gap_sec:
            self.true_since = None
            if self.active:
                self.false_since = None          # gap: neither confirms nor clears an active fault
        self.last_t = t
        event = None
        if cond is True:
            self.false_since = None
            if self.true_since is None:
                self.true_since = t
            if not self.active and t - self.true_since >= self.for_sec:
                self.active, self.started_at, event = True, t, "triggered"
        elif cond is False:
            self.true_since = None
            if self.active:
                if self.false_since is None:
                    self.false_since = t
                if t - self.false_since >= self.clear_after_sec:
                    self.active, self.false_since, event = False, None, "cleared"
        else:
            self.true_since = None
        return event


def interpret_action(rule: A.Rule, ctx_summary: dict | None = None) -> dict:
    """Fault action interpreter: pure data, never executes anything."""
    return {"fault_type": rule.fault_type, "severity": rule.severity, "persistence_sec": rule.for_sec,
            "context": ctx_summary or {}}
