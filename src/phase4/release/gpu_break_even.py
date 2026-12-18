"""Find the first measured CPU/GPU break-even point at equal offered load.

Run with python -m src.phase4.release.gpu_break_even measurements.json.
Inputs: target_p95_ms, min_acceptance (fraction), and samples (list).
Each sample has request_rps, parity (boolean), and cpu/gpu objects with
p95_ms, accepted_rps and all-in hourly_cost in the same currency. Measure
warmed fleets under the same workload and account for idle capacity, host
and accelerator costs. Only mark parity after checking retrieval and answer
quality against the frozen baseline. The result does not interpolate.
"""

import argparse
from decimal import Decimal
import json
from pathlib import Path


def _number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise ValueError(f"{name} must be a number")
    number = Decimal(str(value))
    if not number.is_finite() or number < 0:
        raise ValueError(f"{name} must be finite and nonnegative")
    return number


def _option(option, load, target, acceptance):
    hourly = _number(option["hourly_cost"], "hourly_cost")
    accepted = _number(option["accepted_rps"], "accepted_rps")
    p95 = _number(option["p95_ms"], "p95_ms") if option["p95_ms"] is not None else None
    if accepted > load or (accepted > 0 and p95 is None):
        raise ValueError("accepted throughput or p95 is inconsistent with offered load")
    eligible = accepted > 0 and p95 <= target and accepted >= load * acceptance
    unit = hourly / (accepted * 3600) if accepted else None
    return hourly, unit, eligible


def evaluate(measurements):
    target = _number(measurements["target_p95_ms"], "target_p95_ms")
    acceptance = _number(measurements["min_acceptance"], "min_acceptance")
    samples = measurements["samples"]
    if target <= 0 or not 0 < acceptance <= 1 or not isinstance(samples, list) or not samples:
        raise ValueError("positive p95 target, acceptance in (0,1] and measured samples are required")

    seen, rows = set(), []
    for sample in samples:
        load = _number(sample["request_rps"], "request_rps")
        parity = sample["parity"]
        if load <= 0 or load in seen or type(parity) is not bool:
            raise ValueError("samples require unique positive loads and a boolean parity verdict")
        seen.add(load)
        cpu_hour, cpu_unit, cpu_ok = _option(sample["cpu"], load, target, acceptance)
        gpu_hour, gpu_unit, gpu_ok = _option(sample["gpu"], load, target, acceptance)
        break_even = parity and cpu_ok and gpu_ok and gpu_hour <= cpu_hour and gpu_unit <= cpu_unit
        rows.append((load, {
            "request_rps": str(load),
            "cpu_meets_slo": cpu_ok,
            "gpu_meets_slo": gpu_ok,
            "parity": parity,
            "cpu_cost_per_accepted_request": str(cpu_unit) if cpu_unit is not None else None,
            "gpu_cost_per_accepted_request": str(gpu_unit) if gpu_unit is not None else None,
            "economic_break_even": break_even,
            "gpu_only_meets_slo_with_parity": parity and gpu_ok and not cpu_ok,
        }))
    rows.sort()
    report = [row for _, row in rows]
    return {
        "break_even_rps": next((row["request_rps"] for row in report if row["economic_break_even"]), None),
        "samples": report,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("measurements", type=Path)
    args = parser.parse_args()
    try:
        samples = json.loads(args.measurements.read_text(encoding="utf-8"), parse_float=Decimal)
        result = evaluate(samples)
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError) as exc:
        parser.exit(2, f"invalid benchmark input: {exc}\n")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
