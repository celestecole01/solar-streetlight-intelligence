"""Static type and unit checking. Units are exponent maps over base symbols (W = V*A)."""
import difflib
from dataclasses import dataclass

from . import ast as A
from .errors import DslError

Unit = frozenset  # frozenset of (symbol, exponent)
NONE: Unit = frozenset()
V, AMP, PCT, DEGC, LUX, DBM, SEC = (frozenset({(s, 1)}) for s in ("V", "A", "pct", "degC", "lux", "dBm", "s"))
WATT = frozenset({("V", 1), ("A", 1)})


@dataclass(frozen=True)
class Field:
    type: str           # num | bool | str
    unit: Unit = NONE
    doc: str = ""


FIELDS: dict[str, Field] = {
    "solar_v": Field("num", V, "PV voltage"), "solar_i": Field("num", AMP, "PV current"),
    "solar_w": Field("num", WATT, "PV power"), "battery_v": Field("num", V, "battery terminal voltage"),
    "led_i": Field("num", AMP, "LED current"), "led_w": Field("num", WATT, "LED power"),
    "led_pwm_pct": Field("num", PCT, "commanded PWM"), "led_state": Field("bool", NONE, "LED commanded on"),
    "temp_c": Field("num", DEGC, "temperature"), "ambient_lux": Field("num", LUX, "ambient light"),
    "rssi_dbm": Field("num", DBM, "Wi-Fi RSSI"), "quality_flag": Field("str", NONE, "valid|suspect|sensor_fault|stale"),
    # derived (computed by diagnostics.context from history; documented in docs/rule_dsl.md)
    "is_night": Field("bool", NONE, "solar elevation below -3 degrees"),
    "solar_yield_ratio": Field("num", NONE, "measured solar W / clear-sky estimate W (daylight only)"),
    "led_current_ratio": Field("num", NONE, "measured LED A / expected A at commanded PWM"),
    "battery_slope_mv_per_h": Field("num", NONE, "battery voltage trend over last 60 min, mV/h"),
    "led_runtime_ratio": Field("num", NONE, "LED on-time / dark time over last 24 h"),
    "data_age_sec": Field("num", SEC, "seconds since the previous reading"),
    "sensor_flatline": Field("bool", NONE, "10 identical consecutive values on a normally varying channel"),
    "quality_bad": Field("bool", NONE, "quality flag is not valid"),
    "restarts_1h": Field("num", NONE, "distinct boot IDs seen in the last hour minus one"),
    "peer_residual_pct": Field("num", NONE, "yield deviation from compatible peers, percent"),
}
SEVERITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")


def _unit_str(u: Unit) -> str:
    return "*".join(f"{s}^{e}" if e != 1 else s for s, e in sorted(u)) or "dimensionless"


def _mul(a: Unit | None, b: Unit | None, sign: int) -> Unit | None:
    if a is None and b is None:
        return None
    d = dict(a or ())
    for s, e in (b or ()):
        d[s] = d.get(s, 0) + sign * e
    return frozenset((s, e) for s, e in d.items() if e != 0)


def check(rule: A.Rule) -> list[DslError]:
    errors: list[DslError] = []

    def err(node, msg):
        errors.append(DslError(msg, node.pos.line, node.pos.col, node.pos.length))

    def infer(n) -> tuple[str, Unit | None]:   # unit None == unitless literal (wildcard)
        if isinstance(n, A.Num): return "num", None
        if isinstance(n, A.Str): return "str", NONE
        if isinstance(n, A.Bool): return "bool", NONE
        if isinstance(n, A.Ident):
            f = FIELDS.get(n.name)
            if f is None:
                hint = difflib.get_close_matches(n.name, FIELDS, n=1)
                err(n, f"unknown field {n.name!r}" + (f"; did you mean {hint[0]!r}?" if hint else ""))
                return "?", NONE
            return f.type, f.unit
        if isinstance(n, A.Unary):
            t, u = infer(n.operand)
            if n.op == "NOT":
                if t not in ("bool", "?"): err(n, "NOT needs a boolean operand")
                return "bool", NONE
            if t not in ("num", "?"): err(n, "unary '-' needs a number")
            return "num", u
        lt, lu = infer(n.left); rt, ru = infer(n.right)
        if "?" in (lt, rt):
            return ("bool" if n.op in ("AND", "OR", "<", "<=", ">", ">=", "==", "!=") else "num"), NONE
        if n.op in ("AND", "OR"):
            if lt != "bool" or rt != "bool": err(n, f"{n.op} needs boolean operands")
            return "bool", NONE
        if n.op in ("<", "<=", ">", ">=", "==", "!="):
            if lt != rt:
                err(n, f"cannot compare {lt} with {rt}")
            elif lt != "num" and n.op not in ("==", "!="):
                err(n, f"'{n.op}' needs numbers")
            elif lt == "num" and lu is not None and ru is not None and lu != ru:
                err(n, f"unit mismatch: {_unit_str(lu)} vs {_unit_str(ru)}")
            return "bool", NONE
        if lt != "num" or rt != "num":
            err(n, f"'{n.op}' needs numbers")
            return "num", NONE
        if n.op in ("+", "-", "%"):
            if lu is not None and ru is not None and lu != ru:
                err(n, f"unit mismatch: {_unit_str(lu)} {n.op} {_unit_str(ru)}")
            return "num", lu if lu is not None else ru
        if n.op == "*":
            return "num", _mul(lu, ru, 1)
        return "num", _mul(lu, ru, -1)        # '/'

    t, _ = infer(rule.condition)
    if t not in ("bool", "?"):
        err(rule.condition, "the WHEN condition must be a boolean expression")
    if rule.for_sec < 0 or rule.for_sec > 7 * 86400:
        errors.append(DslError("FOR duration must be at most 7d", rule.pos.line, rule.pos.col))
    if rule.severity not in SEVERITIES:
        errors.append(DslError("invalid severity", rule.pos.line, rule.pos.col))
    return errors
