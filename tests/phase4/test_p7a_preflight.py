import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from src.phase4.release import onnx_cpu
from src.phase4.release.gpu_break_even import evaluate
from src.phase4.release.preflight import bootstrap_preflight


@pytest.mark.parametrize(("cpuinfo", "passed", "detail"), [
    ("flags : avx avx2\nflags : avx2 sse\n", True, "Supported"),
    ("flags : avx2\nflags : avx avx512f\n", False, "Unsupported"),
    ("Features : asimd\n", False, "Unsupported"),
    ("processor : 0\n", False, "Unknown"),
])
def test_linux_worker_cpu_flags(tmp_path, cpuinfo, passed, detail):
    data = tmp_path / "cpuinfo"
    data.write_text(cpuinfo)
    result = onnx_cpu.check_avx2(system="Linux", cpuinfo=data)
    assert result.passed is passed and detail in result.detail


def test_worker_cpu_failure_is_blocking_and_includes_arvan_guidance(capsys):
    with patch.object(onnx_cpu, "check_avx2", return_value=onnx_cpu.Check("avx2", False, "Unknown")):
        assert onnx_cpu.main([]) == 1
        assert onnx_cpu.main(["--warn-only"]) == 0
    err = capsys.readouterr().err
    assert "ERROR ONNX_AVX2" in err and "WARNING ONNX_AVX2" in err and "آروان" in err


def test_production_and_preview_preflight_use_same_probe(tmp_path):
    cpu = lambda: onnx_cpu.Check("avx2", False, "Unsupported.")
    with patch("src.phase4.release.preflight.load_configuration"):
        prod = bootstrap_preflight("production", tmp_path, avx2_check=cpu, meminfo=tmp_path / "absent")[0]
        preview = bootstrap_preflight("ip_test", tmp_path, avx2_check=cpu, meminfo=tmp_path / "absent")[0]
    assert not prod.passed and "آروان" in prod.detail
    assert preview.passed and "does not load" in preview.detail


def sample(rate, cpu_hour, gpu_hour, *, cpu_p95=100, gpu_p95=70, parity=True, cpu_accepted=None):
    return {"request_rps": rate, "parity": parity,
            "cpu": {"p95_ms": cpu_p95, "hourly_cost": cpu_hour,
                    "accepted_rps": rate if cpu_accepted is None else cpu_accepted},
            "gpu": {"p95_ms": gpu_p95, "hourly_cost": gpu_hour, "accepted_rps": rate}}


def benchmark(*samples):
    return {"target_p95_ms": 150, "min_acceptance": 0.99, "samples": list(samples)}


def test_break_even_is_first_eligible_measured_rate():
    result = evaluate(benchmark(sample(60, 6, 5), sample(20, 2, 4), sample(40, 4, 4)))
    assert result["break_even_rps"] == "40"
    assert result["samples"][1]["cpu_cost_per_accepted_request"] == result["samples"][1]["gpu_cost_per_accepted_request"]


def test_gpu_only_slo_is_not_economic_break_even():
    result = evaluate(benchmark(sample(20, 4, 3, parity=False), sample(30, 4, 3, gpu_p95=200),
                                sample(40, 4, 3, cpu_p95=200), sample(50, 4, 3, cpu_accepted=30)))
    assert result["break_even_rps"] is None
    assert [row["gpu_only_meets_slo_with_parity"] for row in result["samples"]] == [False, False, True, True]


@pytest.mark.parametrize("samples", [
    [sample(5, 1, 1), sample(5, 1, 1)],
    [sample(5, -1, 1)],
    [sample(5, 1, 1, cpu_accepted=6)],
    [sample(5, 1, 1, gpu_p95=float("nan"))],
])
def test_invalid_benchmark_input(samples):
    with pytest.raises(ValueError):
        evaluate(benchmark(*samples))


def test_json_calculator_cli(tmp_path):
    source = tmp_path / "paired-loads.json"
    source.write_text(json.dumps(benchmark(sample(20, 2, 2))))
    result = subprocess.run([sys.executable, "-m", "src.phase4.release.gpu_break_even", str(source)],
                            cwd=Path(__file__).resolve().parents[2], check=True, capture_output=True, text=True)
    assert json.loads(result.stdout)["break_even_rps"] == "20"
