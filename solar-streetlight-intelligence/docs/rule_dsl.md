# Rule DSL

```
WHEN <condition> [FOR <duration>] THEN <FAULT_NAME>, <LOW|MEDIUM|HIGH|CRITICAL>
WHEN battery_v < 11.2 AND led_state FOR 15m THEN FAULT_LOW_BATTERY, HIGH
```
Keywords are case-insensitive; `#` starts a comment. Durations: `s`, `m`, `h`, `d` (max 7d), only after FOR.

**Operators:** `+ - * / %`, `< <= > >= == !=`, `AND OR NOT` (`!` also means NOT), parentheses. Comparisons do not chain.
**Literals:** numbers, `'strings'`, `true`/`false`. **No** function calls, attribute access, indexing, imports or assignments: the grammar cannot express them.

## Implementation
Hand-written lexer -> recursive-descent parser -> AST -> static type/unit checker -> safe evaluator. The evaluator only dispatches on an explicit operator allowlist. `eval`/`exec` are never used.
Limits: 2000 characters, 400 tokens, nesting depth 24, 500 operations per evaluation.

## Semantics
- Unknown inputs (missing field, NaN, divide by zero) give an unknown value (Kleene logic). An unknown condition never counts as true and restarts the FOR clock.
- FOR requires the condition to hold continuously in sample time. A gap over 300 s restarts the clock; the engine never assumes the condition held across missing data.
- Clearing uses a 10-minute debounce (hysteresis) so flicker does not close and reopen faults.
- Units: V, A, W (= V*A), %, degC, lux, dBm, s. Comparing mismatched units is a type error. Bare numbers adopt the other operand's unit.

## Fields
Raw: solar_v, solar_i, solar_w, battery_v, led_i, led_w, led_pwm_pct, led_state, temp_c, ambient_lux, rssi_dbm, quality_flag.
Derived: is_night, solar_yield_ratio (3 h smoothed measured vs clear-sky estimate), led_current_ratio, battery_slope_mv_per_h (60 min), led_runtime_ratio (24 h), data_age_sec, sensor_flatline, quality_bad, restarts_1h, peer_residual_pct.

## Known limits
`solar_yield_ratio` compares with a clear-sky estimate, so persistent overcast lowers it. The seed rule therefore also requires `peer_residual_pct`, which stays unknown (rule cannot fire) with fewer than three comparable peers.
The 11 seed rules use thresholds suited to a 12 V lead-acid pole; tune them per site.
