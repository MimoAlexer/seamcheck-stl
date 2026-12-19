"""Independent graph oracle for Seamcheck's binary STL entry point.

Use exact integer minors and small, explicit adjacency graphs. The quadratic
face search is deliberate here: the reference favors simplicity over speed.
"""

import itertools
import json
import os
import random
import struct
import subprocess
import unittest
from collections import defaultdict
from pathlib import Path

BINARY = os.environ.get("SEAMCHECK_BIN", Path(__file__).resolve().parents[1] / "build/seamcheck")


def encode(triangles):
    """Zero normals keep this comparison independent of normal generation."""
    header = struct.pack("<80sI", b"solid graph oracle", len(triangles))
    records = (struct.pack("<12fH", 0, 0, 0, *a, *b, *c, 0) for a, b, c in triangles)
    return header + b"".join(records)


def components(graph):
    unseen = set(graph)
    count = 0
    while unseen:
        count += 1
        stack = [unseen.pop()]
        while stack:
            for neighbor in graph[stack.pop()]:
                if neighbor in unseen:
                    unseen.remove(neighbor)
                    stack.append(neighbor)
    return count


def has_area(a, b, c):
    return any((b[i] - a[i]) * (c[j] - a[j]) != (b[j] - a[j]) * (c[i] - a[i])
               for i, j in itertools.combinations(range(3), 2))


def reference(triangles):
    points = [v for face in triangles for v in face]
    bounds = None
    if points:
        axes = list(zip(*points))
        bounds = {"min": list(map(min, axes)), "max": list(map(max, axes))}

    faces = [f for f in triangles if has_area(*f)]
    sets = [frozenset(f) for f in faces]
    adjacency = {i: [] for i in range(len(faces))}
    for i, j in itertools.combinations(adjacency, 2):
        if len(sets[i] & sets[j]) >= 2:
            adjacency[i].append(j)
            adjacency[j].append(i)

    directions = defaultdict(list)
    links = defaultdict(lambda: defaultdict(list))
    for a, b, c in faces:
        for v, x, y in ((a, b, c), (b, c, a), (c, a, b)):
            directions[tuple(sorted((x, y)))].append(x < y)
            # Each face contributes the opposite edge to the link at v.
            # Lists preserve parallel edges from duplicate triangle records.
            links[v][x].append(y)
            links[v][y].append(x)

    singular = sum(components(link) != 1 or any(len(ns) > 2 for ns in link.values())
                   for link in links.values())
    duplicates = len(faces) - len(set(sets))
    degenerate = len(triangles) - len(faces)
    boundary = sum(len(ds) == 1 for ds in directions.values())
    crowded = sum(len(ds) > 2 for ds in directions.values())
    conflicts = sum(len(ds) == 2 and ds[0] == ds[1] for ds in directions.values())
    return {
        "triangles": len(triangles),
        "degenerate_triangles": degenerate,
        "duplicate_triangles": duplicates,
        "vertices": len(links),
        "edges": len(directions),
        "boundary_edges": boundary,
        "nonmanifold_edges": crowded,
        "nonmanifold_vertices": singular,
        "winding_conflicts": conflicts,
        "components": components(adjacency),
        "watertight": bool(faces) and not any((singular, duplicates, degenerate, boundary, crowded)),
        "bounds": bounds,
    }


class ReferenceTests(unittest.TestCase):
    def compare(self, triangles):
        result = subprocess.run([BINARY, "--json", "-"], input=encode(triangles),
                                capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        actual = json.loads(result.stdout)
        expected = reference(triangles)
        if actual["bounds"] is not None:
            actual["bounds"] = {k: actual["bounds"][k] for k in ("min", "max")}
        self.assertIs(type(actual["watertight"]), bool)
        self.assertEqual({k: actual[k] for k in expected}, expected)

    def test_small_meshes(self):
        o, x, y, z = (0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)
        tetra = [(o, y, x), (o, x, z), (o, z, y), (x, y, z)]
        reflected = [tuple((-a, -b, -c) for a, b, c in f) for f in tetra]
        shifted = [tuple((a + 3, b, c) for a, b, c in f) for f in tetra]
        cases = {
            "empty": [],
            "collinear": [(o, x, (2, 0, 0))],
            "closed": tetra,
            "open": tetra[1:],
            "flipped": [tetra[0][::-1]] + tetra[1:],
            "separate shells": tetra + shifted,
            "point contact": tetra + reflected,
            "crowded edge": tetra + [(x, o, (0, 0, -1))],
            "opposite copies": [(o, x, y), (y, x, o)],
            "degenerate bridge": tetra + shifted + [(x, (3, 0, 0), (-9, 0, 0))],
        }
        for name, triangles in cases.items():
            with self.subTest(case=name):
                self.compare(triangles)

    def test_seeded_triangle_soups(self):
        points = list(itertools.product((-1, 0, 1), (-1, 1), (0, 2)))
        for seed in range(32):
            rng = random.Random(seed)
            triangles = []
            for _ in range(rng.randint(3, 26)):
                if triangles and rng.random() < 0.2:
                    face = rng.choice(triangles)[::-1]
                else:
                    face = tuple(rng.choices(points, k=3))
                triangles.append(face)
            with self.subTest(seed=seed):
                self.compare(triangles)


if __name__ == "__main__":
    unittest.main()
