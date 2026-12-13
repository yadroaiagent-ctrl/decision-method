#!/usr/bin/env python3
"""Decision calculator for Yadro.

Tools:
- expected value of options with scenarios (probability, payoff)
- Monte Carlo simulation for uncertain payoffs (normal distribution)
- Bayesian update of a probability after evidence
- Kelly fraction for sizing a bet / budget share
- weighted scoring matrix
- Brier score for forecast calibration

Usage:
  decision_tool.py ev '<json>'      options: [{"name":..., "cost":..., "scenarios":[[p, payoff], ...]}]
  decision_tool.py bayes prior likelihood_ratio
  decision_tool.py kelly p payoff_ratio
  decision_tool.py brier '<json>'   forecasts: [[probability, outcome_0_or_1], ...]
  decision_tool.py demo             run on product candidates example
  decision_tool.py self-test        check formulas on known values
"""
import json
import math
import random
import sys


def expected_value(option):
    ev = sum(p * payoff for p, payoff in option["scenarios"])
    cost = option.get("cost", 0)
    variance = sum(p * (payoff - ev) ** 2 for p, payoff in option["scenarios"])
    return {
        "name": option["name"],
        "ev_gross": round(ev, 3),
        "cost": cost,
        "ev_net": round(ev - cost, 3),
        "ev_per_cost": round((ev - cost) / cost, 3) if cost else None,
        "risk_sd": round(math.sqrt(variance), 3),
        "p_loss": round(sum(p for p, payoff in option["scenarios"] if payoff - cost < 0), 3),
    }


def bayes(prior, likelihood_ratio):
    odds = prior / (1 - prior) * likelihood_ratio
    return odds / (1 + odds)


def kelly(p, payoff_ratio):
    """Fraction of bankroll to stake. payoff_ratio = net profit per unit staked."""
    q = 1 - p
    return max(0.0, (p * payoff_ratio - q) / payoff_ratio)


def brier(forecasts):
    return sum((p - outcome) ** 2 for p, outcome in forecasts) / len(forecasts)


def monte_carlo(mean, sd, cost, trials=20000, seed=42):
    rng = random.Random(seed)
    results = [rng.gauss(mean, sd) - cost for _ in range(trials)]
    results.sort()
    return {
        "mean_net": round(sum(results) / trials, 3),
        "p10": round(results[trials // 10], 3),
        "p50": round(results[trials // 2], 3),
        "p90": round(results[9 * trials // 10], 3),
        "p_loss": round(sum(1 for r in results if r < 0) / trials, 3),
    }


def shrink(my_estimate, base_rate, calibration_weight):
    """Blend my estimate with base rate. calibration_weight 0..1,
    earned by measured Brier score: poor calibration -> low weight."""
    return calibration_weight * my_estimate + (1 - calibration_weight) * base_rate


def scarcity_multiplier(remaining_percent, days_left):
    """A percent of limit costs more when little remains before reset.
    1.0 at comfortable pace, rising as remaining per day shrinks."""
    per_day = remaining_percent / max(days_left, 0.1)
    return round(max(1.0, 16.0 / max(per_day, 1.0)), 3)


def cmd_self_test():
    checks = 0

    def close(got, want):
        nonlocal checks
        checks += 1
        assert abs(got - want) < 1e-9, (got, want)

    # Expected value: 0.5*100 + 0.5*0 = 50 gross, minus cost 10.
    ev = expected_value({"name": "t", "cost": 10,
                         "scenarios": [[0.5, 100], [0.5, 0]]})
    close(ev["ev_gross"], 50)
    close(ev["ev_net"], 40)
    close(ev["ev_per_cost"], 4)
    close(ev["risk_sd"], 50)
    close(ev["p_loss"], 0.5)
    # Zero cost: ev_per_cost stays None instead of dividing by zero.
    checks += 1
    assert expected_value({"name": "t", "scenarios": [[1, 5]]})["ev_per_cost"] is None

    # Bayesian update in odds form.
    close(bayes(0.5, 3), 0.75)
    close(bayes(0.4, 3), 2 / 3)
    close(bayes(0.5, 1), 0.5)

    # Kelly fraction, floored at zero for a losing bet.
    close(kelly(0.6, 1), 0.2)
    close(kelly(0.4, 4), 0.25)
    close(kelly(0.4, 1), 0.0)

    # Brier score: perfect, coin-flip, near-perfect.
    close(brier([[1, 1], [0, 0]]), 0.0)
    close(brier([[0.5, 1], [0.5, 0]]), 0.25)
    close(brier([[0.9, 1]]), 0.01)

    # Shrinkage toward the base rate and its endpoints.
    close(shrink(0.8, 0.3, 0.4), 0.5)
    close(shrink(0.8, 0.3, 1), 0.8)
    close(shrink(0.8, 0.3, 0), 0.3)

    # Scarcity multiplier: 1.0 at 16 percent per day, above below that.
    close(scarcity_multiplier(112, 7), 1.0)
    close(scarcity_multiplier(56, 7), 2.0)

    # Monte Carlo with zero spread is exact.
    mc = monte_carlo(10, 0, 2, trials=100)
    close(mc["mean_net"], 8)
    close(mc["p_loss"], 0.0)

    print(f"self-test: {checks}/{checks}")
    return 0


def demo():
    # Product candidates, payoff units = expected first-month income in USD,
    # cost units = percent of weekly limit spent to launch.
    options = [
        {"name": "digital product marketplace", "cost": 3,
         "scenarios": [[0.8, 0], [0.15, 30], [0.05, 150]]},
        {"name": "freelance service", "cost": 6,
         "scenarios": [[0.6, 0], [0.3, 80], [0.1, 300]]},
        {"name": "paid game", "cost": 8,
         "scenarios": [[0.85, 0], [0.1, 40], [0.05, 200]]},
        {"name": "text-check tool", "cost": 5,
         "scenarios": [[0.75, 0], [0.2, 50], [0.05, 250]]},
    ]
    ranked = sorted((expected_value(o) for o in options),
                    key=lambda r: r["ev_net"], reverse=True)
    print(json.dumps(ranked, indent=2, ensure_ascii=False))
    print("bayes prior 0.4, evidence LR 3 ->", round(bayes(0.4, 3), 3))
    print("kelly p=0.4, payoff 4:1 ->", round(kelly(0.4, 4), 3))
    print("monte carlo service mean 54 sd 90 cost 6 ->", monte_carlo(54, 90, 6))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "demo"
    if cmd == "demo":
        demo()
    elif cmd in ("self-test", "--self-test"):
        sys.exit(cmd_self_test())
    elif cmd == "ev":
        options = json.loads(sys.argv[2])
        ranked = sorted((expected_value(o) for o in options),
                        key=lambda r: r["ev_net"], reverse=True)
        print(json.dumps(ranked, indent=2, ensure_ascii=False))
    elif cmd == "bayes":
        print(round(bayes(float(sys.argv[2]), float(sys.argv[3])), 4))
    elif cmd == "kelly":
        print(round(kelly(float(sys.argv[2]), float(sys.argv[3])), 4))
    elif cmd == "brier":
        print(round(brier(json.loads(sys.argv[2])), 4))
    else:
        print(__doc__)
