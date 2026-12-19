"""End-to-end checks against the same executable a user invokes."""

import hashlib
import json
import math
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.meshes import HEADER, cube, encode, pack, samples

ROOT = Path(__file__).resolve().parents[1]
BIN = Path(os.environ.get("SEAMCHECK_BIN", ROOT / "build/seamcheck")).resolve()
FIXTURES = ROOT / "fixtures"
EXAMPLES = ROOT / "examples"
O, X, Y, Z = (0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)


def reject_constant(token):
    raise ValueError("invalid JSON number " + token)


def cli(*args, data=b"", cwd=ROOT):
    return subprocess.run([BIN, *args], input=data, capture_output=True, cwd=cwd, timeout=20)


class CliTest(unittest.TestCase):
    def report(self, data, *flags, code=0):
        result = cli("--json", *flags, "-", data=data)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertEqual(result.stderr, b"")
        obj = json.loads(result.stdout, parse_constant=reject_constant)
        self.assertEqual(obj["schema_version"], 1)
        self.assertIs(type(obj["clean"]), bool)
        self.assertEqual(obj["clean"], obj["watertight"] and obj["winding_consistent"]
                         and obj["normals_consistent"])
        n = obj["normals"]
        self.assertEqual(sum(n[k] for k in ("aligned", "opposed", "skewed", "missing",
                                           "nonfinite", "unchecked")), obj["triangles"])
        self.assertEqual(n["unchecked"], obj["degenerate_triangles"])
        return obj

    def invalid(self, data, reason, *flags):
        result = cli("--json", *flags, "-", data=data)
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertIn(reason, result.stderr.decode())

    def test_help_and_version(self):
        for arg, expected in [("-h", b"Usage"), ("--help", b"--max-facets"),
                              ("--version", b"seamcheck 1.0.0")]:
            result = cli(arg)
            self.assertEqual(result.returncode, 0)
            self.assertIn(expected, result.stdout)
            self.assertEqual(result.stderr, b"")

    def test_usage_errors(self):
        for args in [[], ["--json"], ["--bogus", "-"], ["a", "b"],
                     ["--samples", "-1", "-"], ["--samples", "51", "-"],
                     ["--samples", "1.5", "-"], ["--max-facets", "0", "-"],
                     ["--max-facets", "1431655766", "-"], ["--max-facets"],
                     ["--samples", "99999999999999", "-"]]:
            with self.subTest(args=args):
                result = cli(*args)
                self.assertEqual(result.returncode, 2)
                self.assertIn(b"--help", result.stderr)
                self.assertEqual(result.stdout, b"")

    def test_filename_with_leading_dash_and_space(self):
        with tempfile.TemporaryDirectory(dir=BIN.parent) as temp:
            name = "-example mesh.stl"
            data = (FIXTURES / "closed.stl").read_bytes()
            (Path(temp) / name).write_bytes(data)
            result = cli("--json", "--", name, cwd=temp)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, cli("--json", "-", data=data).stdout)

    def test_file_errors(self):
        result = cli("--json", FIXTURES / "does-not-exist.stl")
        self.assertEqual(result.returncode, 4)
        self.assertIn(b"cannot open", result.stderr)
        self.assertEqual(result.stdout, b"")

    @unittest.skipUnless(sys.platform.startswith("linux") and Path("/dev/full").exists(),
                         "Linux /dev/full unavailable")
    def test_output_failure(self):
        for args in [["--json", FIXTURES / "closed.stl"], ["--help"], ["--version"]]:
            with self.subTest(args=args), open("/dev/full", "wb") as sink:
                result = subprocess.run([BIN, *args], stdout=sink, stderr=subprocess.PIPE, timeout=10)
                self.assertEqual(result.returncode, 4)
                self.assertIn(b"writing output", result.stderr)

    @unittest.skipUnless(os.name == "posix", "requires POSIX pipe semantics")
    def test_closed_stdout_pipe(self):
        for args in [["--json", FIXTURES / "open.stl"], ["--help"], ["--version"]]:
            reader, writer = os.pipe()
            os.close(reader)
            with self.subTest(args=args), os.fdopen(writer, "wb") as sink:
                result = subprocess.run([BIN, *args], stdout=sink, stderr=subprocess.PIPE, timeout=10)
                self.assertEqual(result.returncode, 4)
                self.assertIn(b"writing output", result.stderr)

    def test_fixture_bytes_and_file_vs_stdin(self):
        hashes = json.loads((ROOT / 'tests/fixture_hashes.json').read_text())
        self.assertEqual(set(hashes), {name + '.stl' for name in samples()})
        for name, records in samples().items():
            with self.subTest(name=name):
                path = FIXTURES / (name + ".stl")
                data = path.read_bytes()
                self.assertEqual(data, encode(records))
                self.assertEqual(hashlib.sha256(data).hexdigest(), hashes[path.name])
                self.assertEqual(len(data), 84 + 50 * len(records))
                by_file = cli("--json", path)
                self.assertEqual(by_file.returncode, 0, by_file.stderr)
                self.assertEqual(by_file.stdout, cli("--json", "-", data=data).stdout)

    def test_saved_examples(self):
        for name, mode, suffix in [("closed", [], "txt"), ("open", ["--json"], "json"),
                                   ("broken", ["--json"], "json")]:
            result = cli(*mode, FIXTURES / (name + ".stl"))
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout.decode().splitlines(),
                             (EXAMPLES / f"{name}.{suffix}").read_text().splitlines())

    def test_clean_gate_and_distinct_failure_modes(self):
        # components, boundary, singular vertices, winding conflicts, closed, normals, clean
        cases = {
            "closed":  (1, 0, 0, 0, True,  True,  True),
            "open":    (1, 4, 0, 0, False, True,  False),
            "flipped": (1, 0, 0, 3, True,  False, False),
            "broken":  (1, 0, 3, 3, False, False, False),
            "pair":    (2, 0, 0, 0, True,  True,  True),
            "pinch":   (2, 0, 1, 0, False, True,  False),
        }
        fields = ("components", "boundary_edges", "nonmanifold_vertices", "winding_conflicts",
                  "watertight", "normals_consistent", "clean")
        for name, expected in cases.items():
            with self.subTest(name=name):
                data = (FIXTURES / (name + ".stl")).read_bytes()
                obj = self.report(data, "--require-clean", code=0 if expected[-1] else 1)
                self.assertEqual(tuple(obj[key] for key in fields), expected)
                self.assertEqual(self.report(data), obj)

    def test_stored_normals_are_independent_of_topology_and_winding(self):
        records = list(cube())
        records[0] = ((1, 0, 0), *records[0][1:])
        report = self.report(encode(records), "--require-clean", code=1)
        self.assertTrue(report["watertight"])
        self.assertTrue(report["winding_consistent"])
        self.assertFalse(report["normals_consistent"])
        self.assertEqual(report["normals"]["opposed"], 1)
        self.assertEqual(report["examples"], [{"kind": "normal_opposed", "facet": 1}])

    def test_valid_normals_on_reversed_facet(self):
        records = samples()["flipped"]
        records[0] = ((1, 0, 0), *records[0][1:])
        report = self.report(encode(records))
        self.assertTrue(report["watertight"])
        self.assertTrue(report["normals_consistent"])
        self.assertFalse(report["winding_consistent"])
        self.assertEqual(report["winding_conflicts"], 3)

    def test_fully_inward_is_consistent(self):
        inward = [(tuple(-x for x in n), a, c, b, attr) for n, a, b, c, attr in cube()]
        self.assertTrue(self.report(encode(inward))["clean"])

    def test_samples_are_bounded_and_traceable(self):
        records = samples()["broken"]
        obj = self.report(encode(records), "--samples", "1")
        self.assertEqual(obj["duplicate_triangles"], 1)
        self.assertEqual(obj["degenerate_triangles"], 1)
        self.assertEqual(obj["bounds"], {"min": [-1, 0, 0], "max": [1, 1, 1], "extent": [2, 1, 1]})
        self.assertEqual(obj["surface_area"], 6.5)
        self.assertEqual(obj["nonmanifold_edges"], 3)
        self.assertEqual(obj["largest_component_triangles"], 13)
        self.assertEqual(obj["normals"], {
            "aligned": 10, "opposed": 1, "skewed": 1, "nonunit": 1, "missing": 1,
            "nonfinite": 0, "unchecked": 1,
        })
        kinds = {item["kind"]: item for item in obj["examples"]}
        self.assertEqual(len(kinds), len(obj["examples"]))
        self.assertEqual(kinds["duplicate"]["facet"], 13)
        self.assertEqual(kinds["degenerate"]["facet"], 14)
        self.assertIn("end", kinds["nonmanifold_edge"])
        self.assertEqual(kinds["normal_missing"]["facet"], 2)
        zero = self.report(encode(records), "--samples", "0")
        self.assertEqual(zero["examples"], [])
        self.assertEqual(zero["component_samples"], [])
        self.assertEqual(zero["nonmanifold_edges"], obj["nonmanifold_edges"])

    def test_component_samples_do_not_limit_the_totals(self):
        records = [(Z, O, X, Y, 0)] + list(cube(2, (10, 0, 0)))
        report = self.report(encode(records), "--samples", "1")
        self.assertEqual(report["components"], 2)
        self.assertEqual(report["largest_component_triangles"], 48)
        self.assertEqual(report["component_samples"], [{"first_facet": 1, "triangles": 1}])

    def test_binary_layout_explicit_little_endian(self):
        # Hand-written bytes, independent of the fixture generator.
        zero = bytes(4)
        one = bytes.fromhex("0000803f")
        origin = zero * 3
        normal = zero * 2 + one
        record = normal + origin + one + zero * 2 + zero + one + zero + bytes.fromhex("0080")
        data = b"solid\x00\xff".ljust(80, b"\xff") + b"\x01\x00\x00\x00" + record
        result = self.report(data)
        self.assertEqual(result["attributes_nonzero"], 1)
        self.assertTrue(result["normals_consistent"])
        self.assertEqual(result["surface_area"], 0.5)
        self.assertEqual(result["bounds"]["max"], [1, 1, 0])

    def test_empty_mesh(self):
        report = self.report(encode([]), "--require-clean", code=1)
        self.assertIsNone(report["bounds"])
        for flag in ["clean", "watertight", "winding_consistent", "normals_consistent"]:
            self.assertFalse(report[flag])
        for field in ["components", "largest_component_triangles", "edges", "vertices", "surface_area"]:
            self.assertEqual(report[field], 0)

    def test_truncation_and_trailing_bytes(self):
        data = (FIXTURES / "closed.stl").read_bytes()
        for prefix in (b"", b"solid ascii\nendsolid ascii", data[:80], data[:83]):
            self.invalid(prefix, "84-byte")
        for size, record in [(84, 1), (133, 1), (134, 2), (len(data) - 1, 12)]:
            self.invalid(data[:size], f"facet {record} of 12")
        self.invalid(data + b"\x00", "trailing")
        self.invalid(encode([]) + data, "trailing")
        self.invalid(encode(list(cube(10)))[:-2], "facet 1200 of 1200")

    def test_counts_are_limited_before_allocating(self):
        header = HEADER.pack(b"", 0xffffffff)
        self.invalid(header, "4294967295 exceeds")
        self.invalid(HEADER.pack(b"", 2_000_001), "exceeds")
        self.invalid(HEADER.pack(b"", 1_431_655_765), "truncated", "--max-facets", "1431655765")
        self.invalid(HEADER.pack(b"", 2), "exceeds", "--max-facets", "1")
        self.assertTrue(self.report(encode(list(cube())), "--max-facets", "12")["clean"])

    def test_nonfinite_coordinates_are_fatal_even_in_degenerates(self):
        for bad in [float("nan"), float("inf"), -float("inf")]:
            records = [(Z, O, X, Y, 0), (Z, O, O, (0, bad, 0), 0)]
            self.invalid(encode(records), "facet 2 has a non-finite vertex")

    def test_normal_categories_and_tolerances(self):
        def tilted(angle):
            return math.sin(math.radians(angle)), 0, math.cos(math.radians(angle))

        normals = [Z, tilted(0.99), tilted(1.01), tilted(178.99), tilted(179.01),
                   (0, 0, 1.00009), (0, 0, 1.00011), (0, 0, -2), O,
                   (float("nan"), 1, 0), (0, 0, float("inf")), (0, 0, 2**-149)]
        obj = self.report(encode([(n, O, X, Y, 0) for n in normals]))
        self.assertEqual(obj["normals"], {"aligned": 5, "opposed": 2, "skewed": 2,
                                         "nonunit": 3, "missing": 1, "nonfinite": 2,
                                         "unchecked": 0})

    def test_signed_zero_welds_but_a_one_ulp_gap_remains(self):
        records = list(cube())
        normal, _, b, c, attr = records[0]
        records[0] = (normal, (-0.0, 0, -0.0), b, c, attr)
        self.assertTrue(self.report(encode(records))["clean"])
        records[0] = (normal, (2**-149, 0, 0), b, c, attr)
        changed = self.report(encode(records))
        self.assertFalse(changed["watertight"])
        self.assertEqual(changed["vertices"], 9)
        self.assertEqual(changed["boundary_edges"], 4)

    def test_cancellation_and_binary32_extremes(self):
        huge, tiny = 2**60, 2**-149
        maximum = struct.unpack("<f", bytes.fromhex("ffff7f7f"))[0]
        cases = [
            (((0, 0, -1), (huge, huge, 0), O, (1, 1 + 2**-23, 0), 0), 2**36),
            ((Z, (huge, 3 * huge, 0), O, (80, 240, 0), 0), 0),
            ((Z, O, (tiny, 0, 0), (0, tiny, 0), 0), 2**-299),
            ((Z, (-maximum, 0, 0), (maximum, 0, 0), (0, maximum, 0), 0), maximum**2),
        ]
        for record, area in cases:
            with self.subTest(area=area):
                obj = self.report(encode([record]))
                self.assertEqual(obj["surface_area"], area)
                self.assertEqual(obj["normals"]["aligned"], int(area > 0))
                self.assertEqual(obj["degenerate_triangles"], int(area == 0))
                self.assertLessEqual(obj["bounds"]["extent"][0], 2 * maximum)

    def test_single_component_can_still_have_a_pinched_vertex(self):
        ring = [(1, 0), (0, 1), (-1, -1)]
        p = [(x, y, 1) for x, y in ring]
        q = [(x, y, -1) for x, y in ring]
        faces = []
        for i in range(3):
            j = (i + 1) % 3
            faces.extend([(O, p[i], p[j]), (O, q[j], q[i]),
                          (p[j], p[i], q[i]), (p[j], q[i], q[j])])
        obj = self.report(encode([(O, *face, 0) for face in faces]))
        self.assertEqual((obj["components"], obj["vertices"], obj["edges"]), (1, 7, 18))
        self.assertEqual((obj["boundary_edges"], obj["nonmanifold_edges"], obj["winding_conflicts"]),
                         (0, 0, 0))
        self.assertEqual(obj["nonmanifold_vertices"], 1)
        self.assertFalse(obj["watertight"])

    def test_subdivided_cube_spans_read_blocks(self):
        n = 16
        obj = self.report(encode(list(cube(n))), "--require-clean")
        self.assertEqual(obj["triangles"], 12 * n * n)
        self.assertEqual(obj["vertices"], 6 * n * n + 2)
        self.assertEqual(obj["edges"], 18 * n * n)
        self.assertEqual(obj["surface_area"], 6 * n * n)
        self.assertEqual(obj["bounds"]["extent"], [n] * 3)

    def test_full_input_block_boundary(self):
        record = pack((Z, O, X, Y, 0))
        data = HEADER.pack(b"binary", 1024) + record * 1024
        obj = self.report(data)
        self.assertEqual(obj["duplicate_triangles"], 1023)
        self.assertEqual(obj["nonmanifold_edges"], 3)
        self.assertEqual(obj["components"], 1)


if __name__ == "__main__":
    unittest.main()
