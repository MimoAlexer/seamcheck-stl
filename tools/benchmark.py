"""Benchmark complete Seamcheck processes on verified closed cubes."""

import argparse
import hashlib
import json
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from meshes import write_cube

ROOT = Path(__file__).resolve().parents[1]


def positive_integer(arg):
    value = int(arg)
    if value < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return value


def fingerprint(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_report(report, n):
    expected = {
        "triangles": 12 * n * n, "vertices": 6 * n * n + 2, "edges": 18 * n * n,
        "components": 1, "largest_component_triangles": 12 * n * n,
        "surface_area": 6 * n * n, "boundary_edges": 0, "winding_conflicts": 0,
        "nonmanifold_edges": 0, "nonmanifold_vertices": 0,
        "bounds": {"min": [0, 0, 0], "max": [n, n, n], "extent": [n, n, n]},
        "clean": True, "watertight": True, "normals_consistent": True,
        "winding_consistent": True,
    }
    for field, value in expected.items():
        if report.get(field) != value:
            raise ValueError(f"cube n={n}, expected {field}={value}, got {report.get(field)}")


def measure(binary, path, n, repeats):
    write_cube(path, n)
    count = 12 * n * n
    size = path.stat().st_size
    if size != 84 + 50 * count:
        raise ValueError("unexpected generator file size")
    cmd = [binary, "--json", "--require-clean", "--samples", "0", path]
    runs_ms = []
    for attempt in range(repeats + 1):
        start = time.perf_counter_ns()
        run = subprocess.run(cmd, capture_output=True)
        elapsed_ms = (time.perf_counter_ns() - start) / 1_000_000
        if run.returncode:
            raise RuntimeError(f"CLI exit {run.returncode} on n={n}: {run.stderr or run.stdout}")
        check_report(json.loads(run.stdout), n)
        if attempt > 0:  # omit one warm-up per size
            runs_ms.append(elapsed_ms)

    median = statistics.median(runs_ms)
    return {
        "subdivisions": n, "triangles": count, "bytes": size, "sha256": fingerprint(path),
        "runs_ms": runs_ms, "median_ms": round(median, 6),
        "triangles_per_second": round(count * 1000 / median),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=ROOT / "build" / "seamcheck")
    parser.add_argument("--sizes", type=positive_integer, nargs="+", default=[16, 64, 128, 256])
    parser.add_argument("--repeats", type=positive_integer, default=5)
    parser.add_argument("--json", action="store_true", help="emit raw timings and input hashes")
    args = parser.parse_args()
    if max(args.sizes) > 408:
        parser.error("choose sizes up to 408 to stay within the default CLI facet limit")

    binary = args.binary.resolve()
    version = subprocess.check_output([binary, "--version"], text=True).strip()
    results = []
    if not args.json:
        print(f"{version} | {args.repeats} measured runs after one warm-up per size")
        print("   n    triangles        bytes    min ms  median ms    max ms   triangles/s")
    with tempfile.TemporaryDirectory(prefix="seamcheck-bench-", dir=binary.parent) as temp:
        path = Path(temp) / "cube.stl"
        for n in args.sizes:
            sample = measure(binary, path, n, args.repeats)
            results.append(sample)
            if not args.json:
                times = sample["runs_ms"]
                print(f"{n:4d} {sample['triangles']:12,d} {sample['bytes']:12,d} "
                      f"{min(times):9.2f} {sample['median_ms']:10.2f} {max(times):9.2f} "
                      f"{sample['triangles_per_second']:13,d}")
    if args.json:
        print(json.dumps({
            "binary": version, "system": platform.system(), "arch": platform.machine(),
            "python": sys.version.split()[0], "warmups": 1, "repeats": args.repeats,
            "arguments": ["--json", "--require-clean", "--samples", "0", "<file>"],
            "results": results,
        }, indent=2))


if __name__ == "__main__":
    main()
