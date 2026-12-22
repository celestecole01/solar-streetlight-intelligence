import pytest
from app.dsl import compile_rule, validate_source
from app.dsl.backtest import backtest
from app.dsl.errors import EvaluationLimitError
from app.dsl.lexer import MAX_SOURCE_CHARS, tokenize
from app.dsl.runtime import TemporalState, evaluate_condition, interpret_action

SPEC = "WHEN battery_v < 11.2 AND led_state == true FOR 15m THEN FAULT_LOW_BATTERY, HIGH"


def ev(src, ctx):
    c = compile_rule(f"WHEN {src} THEN FAULT_X, LOW")
    assert c.valid, c.errors
    return evaluate_condition(c.rule, ctx)


def test_spec_example_parses():
    c = compile_rule(SPEC)
    assert c.valid and c.rule.for_sec == 900 and c.rule.fault_type == "FAULT_LOW_BATTERY" and c.rule.severity == "HIGH"
    assert interpret_action(c.rule)["persistence_sec"] == 900


def test_case_insensitive_keywords_comments_and_bang():
    c = compile_rule("# note\nwhen !led_state and battery_v >= 12 then fault_a, medium")
    assert c.valid and c.rule.fault_type == "FAULT_A"


@pytest.mark.parametrize("src,line,col", [
    ("battery_v < 1 THEN FAULT_X, LOW", 1, 1),                       # missing WHEN
    ("WHEN battery_v < 1 FAULT_X, LOW", 1, 20),                       # missing THEN
    ("WHEN battery_v = 1 THEN FAULT_X, LOW", 1, 16),                  # single '='
    ("WHEN battery_v < 1\nTHEN FAULT_X, SEVERE", 2, 15),             # bad severity on line 2
    ("WHEN (battery_v < 1 THEN FAULT_X, LOW", 1, 21),                 # missing ')'
    ("WHEN 1 < battery_v < 5 THEN FAULT_X, LOW", 1, 20),              # chained comparison
])
def test_syntax_error_positions(src, line, col):
    c = compile_rule(src)
    assert not c.valid and (c.errors[0].line, c.errors[0].column) == (line, col)


def test_type_and_unit_errors():
    assert not compile_rule("WHEN battery_v THEN F, LOW").valid                         # num not bool
    assert not compile_rule("WHEN led_state > 1 THEN F, LOW").valid
    assert not compile_rule("WHEN battery_v > solar_i THEN F, LOW").valid                # V vs A
    assert compile_rule("WHEN solar_v * solar_i > 5 THEN F, LOW").valid                   # V*A == W
    assert compile_rule("WHEN solar_v * solar_i > solar_w THEN F, LOW").valid
    assert not compile_rule("WHEN solar_w > battery_v THEN F, LOW").valid
    e = compile_rule("WHEN batery_v < 1 THEN F, LOW").errors[0]
    assert "battery_v" in e.message and e.column == 6
    assert not compile_rule("WHEN quality_flag > 'a' THEN F, LOW").valid
    assert compile_rule("WHEN quality_flag == 'stale' THEN F, LOW").valid


@pytest.mark.parametrize("src", [
    "WHEN __import__('os') THEN F, LOW", "WHEN battery_v.real > 1 THEN F, LOW",
    "WHEN abs(battery_v) > 1 THEN F, LOW", "WHEN open('x') THEN F, LOW", "WHEN [1] THEN F, LOW",
    "WHEN battery_v > 1; import os THEN F, LOW", "WHEN lambda THEN F, LOW"])
def test_no_python_escape_hatches(src):
    assert not compile_rule(src).valid


def test_limits():
    assert not compile_rule("WHEN " + "a" * (MAX_SOURCE_CHARS) + " THEN F, LOW").valid
    deep = "WHEN " + "(" * 40 + "led_state" + ")" * 40 + " THEN F, LOW"
    assert "nesting" in compile_rule(deep).errors[0].message
    many = "WHEN " + " AND ".join(["led_state"] * 250) + " THEN F, LOW"
    assert not compile_rule(many).valid                                                   # >400 tokens
    with pytest.raises(Exception):
        tokenize("x" * (MAX_SOURCE_CHARS + 1))


def test_evaluation_budget_enforced():
    c = compile_rule("WHEN 1+1+1+1+1+1+1+1+1+1 > 5 THEN F, LOW")
    assert c.valid
    assert evaluate_condition(c.rule, {}) is True
    with pytest.raises(EvaluationLimitError):
        evaluate_condition(c.rule, {}, max_ops=8)
    long_chain = compile_rule("WHEN " + " AND ".join(["led_state"] * 100) + " THEN F, LOW")
    assert not long_chain.valid and "deep" in long_chain.errors[0].message


def test_arithmetic_and_precedence():
    assert ev("2 + 3 * 4 == 14", {}) is True
    assert ev("(2 + 3) * 4 == 20", {}) is True
    assert ev("-battery_v < -12", {"battery_v": 12.5}) is True
    assert ev("solar_v * solar_i > 9.8", {"solar_v": 18.0, "solar_i": 0.55}) is True
    assert ev("10 % 3 == 1", {}) is True


def test_unknown_inputs_and_kleene_logic():
    assert ev("battery_v < 11", {}) is None
    assert ev("battery_v < 11 AND led_state", {"led_state": False}) is False
    assert ev("battery_v < 11 OR led_state", {"led_state": True}) is True
    assert ev("battery_v < 11 OR led_state", {"led_state": False}) is None
    assert ev("battery_v < 11", {"battery_v": float("nan")}) is None
    assert ev("solar_w / solar_v > 1", {"solar_w": 5, "solar_v": 0}) is None               # no ZeroDivisionError
    assert ev("NOT led_state", {"led_state": False}) is True


def test_temporal_persistence_and_gap_reset():
    st = TemporalState(for_sec=300, max_gap_sec=120)
    events = [st.update(t, True) for t in range(0, 301, 60)]
    assert events[:-1] == [None] * 5 and events[-1] == "triggered"
    assert st.update(360, True) is None                                                    # no duplicate trigger
    st2 = TemporalState(300, max_gap_sec=120)
    st2.update(0, True); st2.update(60, True)
    assert st2.update(1000, True) is None and st2.true_since == 1000                       # gap restarts clock
    st3 = TemporalState(120)
    st3.update(0, True); st3.update(60, None)                                              # unknown resets
    assert st3.true_since is None


def test_hysteresis_debounce_clear():
    st = TemporalState(for_sec=0, clear_after_sec=180)
    assert st.update(0, True) == "triggered"
    assert st.update(60, False) is None and st.active
    assert st.update(120, True) is None and st.active and st.false_since is None           # flicker ignored
    st.update(180, False)
    assert st.update(360, False) == "cleared" and not st.active


def test_validate_source_summary_shape():
    v = validate_source(SPEC)
    assert v["valid"] and v["ast_summary"]["fields_used"] == ["battery_v", "led_state"] and v["errors"] == []
    bad = validate_source("WHEN")
    assert not bad["valid"] and bad["errors"][0]["line"] == 1 and bad["ast_summary"] is None


def test_backtest_counts_false_triggers():
    c = compile_rule("WHEN battery_v < 11.5 FOR 5m THEN F, LOW")
    samples = [{"t": t * 60.0, "battery_v": 11.0 if 10 <= t <= 20 or 40 <= t <= 50 else 12.5} for t in range(0, 70)]
    r = backtest(c.rule, samples, expected_windows=[(600.0, 1200.0)], clear_after_sec=60, tolerance_sec=60)
    assert r["trigger_count"] == 2 and r["false_trigger_count"] == 1 and r["missed_expected_count"] == 0
    assert r["evaluated_samples"] == 69 + 1
    assert backtest(c.rule, samples)["false_trigger_count"] is None


@pytest.mark.parametrize("src", ["WHEN ² > 1 THEN F, LOW", "WHEN battery_v > 1٣ THEN F, LOW", "WHEN é > 1 THEN F, LOW",
                                 "WHEN battery_v > " + "9" * 400 + " THEN F, LOW", "WHEN \u200b led_state THEN F, LOW",
                                 "WHEN led_state THEN F, LOW\x00"])
def test_unicode_and_oversized_literals_are_rejected_not_crashed(src):
    v = validate_source(src)                        # must return a result, never raise
    assert v["valid"] is False and v["errors"]


def test_long_left_associative_chain_is_rejected_cleanly():
    src = "WHEN " + "+".join(["1"] * 150) + " > 5 THEN F, LOW"
    c = compile_rule(src)
    assert not c.valid and "deeper" in c.errors[0].message


def test_fuzz_never_raises():
    import random
    rng = random.Random(7)
    alphabet = list("()<>=!+-*/% \n\t'\"#,.0123456789_abxyzANDORNOTWHENTHENFOR") + ["battery_v", "led_state", "true", "5m", "É", "²", "\x00"]
    for _ in range(3000):
        src = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 80)))
        v = validate_source(src)
        assert isinstance(v["valid"], bool) and isinstance(v["errors"], list)
        assert not any("internal compiler error" in e["message"] for e in v["errors"]), src      # the safety net must stay unused
