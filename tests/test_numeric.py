"""Compare the native cross product with exact rational minors."""

import json
import math
import os
import random
import struct
import subprocess
import unittest
from fractions import Fraction
from pathlib import Path

from tools.meshes import encode

ROOT = Path(__file__).resolve().parents[1]
BIN = Path(os.environ.get("SEAMCHECK_BIN", ROOT / "build/seamcheck")).resolve()


def finite_binary32(rng):
    bits = (rng.getrandbits(1) << 31) | rng.randrange(0x7f800000)
    return struct.unpack("<f", struct.pack("<I", bits))[0]


def triangle(rng, index):
    if index % 3:
        return tuple(tuple(finite_binary32(rng) for _ in range(3)) for _ in range(3))
    # Almost parallel vectors seen from a distant pivot. Some are exactly parallel.
    large = 2.0 ** rng.randrange(5, 125)
    small = 2.0 ** rng.randrange(-120, 0)
    offset = 2**-23 if index % 2 else 0
    return (large, large, 0), (0, 0, 0), (small, small * (1 + offset), 0)


def geometry(vertices):
    a, b, c = [[Fraction(x) for x in point] for point in vertices]
    cross = [(b[i] - a[i]) * (c[j] - a[j]) - (b[j] - a[j]) * (c[i] - a[i])
             for i, j in [(1, 2), (2, 0), (0, 1)]]
    magnitude = math.hypot(*map(float, cross))
    normal = tuple(float(value) / magnitude if magnitude else 0 for value in cross)
    return magnitude / 2, normal


class NumericTests(unittest.TestCase):
    def test_exact_minor_reference(self):
        rng = random.Random(9301)
        for batch in range(20):
            records, areas = [], []
            for index in range(200):
                vertices = triangle(rng, index)
                area, normal = geometry(vertices)
                records.append((normal, *vertices, 0))
                areas.append(area)
            with self.subTest(batch=batch):
                result = subprocess.run([BIN, "--json", "-"], input=encode(records),
                                        capture_output=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stderr)
                obj = json.loads(result.stdout)
                self.assertEqual(obj["degenerate_triangles"], areas.count(0))
                self.assertEqual(obj["normals"]["aligned"], len(areas) - areas.count(0))
                self.assertTrue(math.isclose(obj["surface_area"], math.fsum(areas), rel_tol=1e-12))
