"""Interpretable adaptive-dimming optimizer (spec Module 4). Deterministic greedy reduction.

Greedy: start every slot at max PWM; while energy > budget, lower the least important slot by
`step_pct` (not below min_pwm). Not a globally optimal solution; assumptions are returned with the plan.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Slot:
    start_h: float
    end_h: float
    importance: float = 1.0     # higher = protect brightness longer
    @property
    def hours(self) -> float:
        d = self.end_h - self.start_h
        return d if d > 0 else d + 24


def plan_energy_wh(slots: list[Slot], pwms: list[float], led_rated_w: float) -> float:
    return sum(led_rated_w * p / 100 * s.hours for s, p in zip(slots, pwms))


def optimize(slots: list[Slot], usable_wh: float, led_rated_w: float, reserve_fraction: float = 0.2,
             discharge_eff: float = 0.9, expected_solar_wh: float = 0.0, min_pwm: float = 10.0,
             max_pwm: float = 100.0, step_pct: float = 5.0, have_discharge_observations: bool = False) -> dict:
    if not slots or usable_wh < 0 or led_rated_w <= 0 or not 0 <= reserve_fraction < 1:
        raise ValueError("invalid optimizer inputs")
    if not 0 <= min_pwm <= max_pwm <= 100:
        raise ValueError("invalid PWM bounds")
    budget = (usable_wh * (1 - reserve_fraction) + expected_solar_wh) * discharge_eff
    pwms = [max_pwm] * len(slots)
    current_wh = plan_energy_wh(slots, pwms, led_rated_w)
    order = sorted(range(len(slots)), key=lambda i: (slots[i].importance, -slots[i].start_h))
    while plan_energy_wh(slots, pwms, led_rated_w) > budget:
        moved = False
        for i in order:
            if pwms[i] - step_pct >= min_pwm - 1e-9:
                pwms[i] -= step_pct
                moved = True
                break
        if not moved:
            break
    energy = plan_energy_wh(slots, pwms, led_rated_w)
    hours = sum(s.hours for s in slots)
    avg_w = energy / hours if hours else 0.0
    autonomy = (usable_wh * (1 - reserve_fraction) * discharge_eff) / avg_w if avg_w > 0 else None
    risk = "high" if energy > budget + 1e-9 else ("medium" if energy > 0.85 * budget else "low")
    return {
        "slots": [{"start_h": s.start_h, "end_h": s.end_h, "pwm_pct": p} for s, p in zip(slots, pwms)],
        "estimated_energy_wh": round(energy, 3), "unoptimized_energy_wh": round(current_wh, 3),
        "energy_budget_wh": round(budget, 3), "estimated_autonomy_hours": None if autonomy is None else round(autonomy, 2),
        "blackout_risk": risk, "estimated_saving_wh": round(current_wh - energy, 3),
        "confidence": "medium" if have_discharge_observations else "low",
        "assumptions": ["Usable energy is supplied by the caller; it is not derived from voltage here.",
                        f"Reserve {reserve_fraction:.0%} kept; discharge efficiency {discharge_eff}.",
                        "LED power scales linearly with PWM.", "Greedy heuristic, not a global optimum.",
                        "All values are estimates, not measurements."],
    }
