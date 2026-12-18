"""Lightweight AVX2 gate, also runnable directly in the frozen Worker container."""

import argparse
from dataclasses import dataclass
from pathlib import Path
import platform
import subprocess
import sys


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str


def check_avx2(system=None, cpuinfo=Path("/proc/cpuinfo"), runner=subprocess.run):
    system = system or platform.system()
    try:
        if system == "Linux":
            flags = [line.partition(":")[2].split() for line in cpuinfo.read_text(encoding="utf-8").splitlines()
                     if line.partition(":")[0].strip().lower() in {"flags", "features"}]
            if not flags:
                return Check("avx2", False, "Unknown: Linux CPU flags are unavailable.")
            supported = all("avx2" in values for values in flags)
        elif system == "Darwin":
            probe = runner(["/usr/sbin/sysctl", "-n", "hw.optional.avx2_0"],
                           capture_output=True, text=True, timeout=3, check=False)
            value = probe.stdout.strip()
            if probe.returncode or value not in {"0", "1"}:
                if platform.machine() == "arm64":
                    return Check("avx2", False, "Unsupported: native Apple Silicon does not expose AVX2.")
                return Check("avx2", False, "Unknown: macOS sysctl did not report AVX2.")
            supported = value == "1"
        else:
            return Check("avx2", False, f"Unknown: AVX2 probe is unavailable on {system}.")
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return Check("avx2", False, "Unknown: CPU feature probe could not be read.")
    return Check("avx2", supported, "Supported." if supported else "Unsupported by at least one reported CPU.")


ARVAN_GUIDANCE = (
    "در آروان از پلن یا میزبان x86_64 با AVX2 استفاده کنید. از پشتیبانی بخواهید "
    "مدل CPU ماشین مجازی پرچم avx2 را به مهمان ارائه کند. پیش از اجرا، پرچم را "
    "داخل VM و دوباره داخل کانتینر Worker با همین بررسی تأیید کنید."
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--warn-only", action="store_true", help="diagnostics without blocking")
    args = parser.parse_args(argv)
    check = check_avx2()
    if check.passed:
        print("AVX2 OK: usable CPU flag visible in the Worker environment.")
        return 0
    prefix = "WARNING" if args.warn_only else "ERROR"
    print(f"{prefix} ONNX_AVX2: {check.detail} {ARVAN_GUIDANCE}", file=sys.stderr)
    return 0 if args.warn_only else 1


if __name__ == "__main__":
    raise SystemExit(main())
