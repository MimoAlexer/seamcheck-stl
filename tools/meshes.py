"""Deterministic synthetic binary STL files, independent of Seamcheck."""

import argparse
import math
import struct
from pathlib import Path

HEADER = struct.Struct("<80sI")
FACET = struct.Struct("<12fH")
LABEL = b"solid Seamcheck synthetic geometry | binary, little endian"
# Each record is (stored normal, first corner, second corner, third corner, attribute).


def cube(n=1, origin=(0, 0, 0)):
    """Subdivide every side of an axis-aligned cube of edge length n."""
    for axis in range(3):
        u, v = (axis + 1) % 3, (axis + 2) % 3
        for side in (0, n):
            normal = [0, 0, 0]
            normal[axis] = 1 if side else -1
            normal = tuple(normal)

            def point(i, j):
                corner = list(origin)
                corner[axis] += side
                corner[u] += i
                corner[v] += j
                return tuple(corner)

            for i in range(n):
                for j in range(n):
                    a, b = point(i, j), point(i + 1, j)
                    c, d = point(i + 1, j + 1), point(i, j + 1)
                    if side == 0:
                        b, d = d, b
                    yield normal, a, b, c, 0
                    yield normal, a, c, d, 0


def pack(record):
    normal, a, b, c, attr = record
    return FACET.pack(*normal, *a, *b, *c, attr)


def encode(records, label=LABEL):
    return HEADER.pack(label, len(records)) + b"".join(map(pack, records))


def write_cube(path, n):
    """Stream the mesh so generation memory stays independent of face count."""
    with path.open("wb") as output:
        output.write(HEADER.pack(LABEL, 12 * n * n))
        for record in cube(n):
            output.write(pack(record))


def samples():
    closed = list(cube())
    flipped = closed.copy()
    normal, a, b, c, attr = flipped[0]
    flipped[0] = (normal, a, c, b, attr)
    broken = flipped.copy()
    broken[1] = ((0, 0, 0), *broken[1][1:])
    broken[2] = ((0, 0, 1), *broken[2][1:])
    broken[3] = ((2, 0, 0), *broken[3][1:])
    broken.append(closed[4])
    broken.append(((0, 0, 0), (0, 0, 0), (0, 0, 0), (-1, 0, 0), 0))
    return {
        "closed": closed,
        "open": closed[:-2],  # remove the two triangles on the top
        "flipped": flipped,
        "broken": broken,
        "pair": closed + list(cube(origin=(3, 0, 0))),
        "pinch": closed + list(cube(origin=(1, 1, 1))),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    fixtures = commands.add_parser("fixtures", help="write all small example meshes")
    fixtures.add_argument("directory", type=Path)
    generate = commands.add_parser("cube", help="write a subdivided cube")
    generate.add_argument("output", type=Path)
    generate.add_argument("--subdivisions", type=int, default=64, metavar="N")
    args = parser.parse_args()
    if args.command == "fixtures":
        args.directory.mkdir(parents=True, exist_ok=True)
        for name, records in samples().items():
            (args.directory / (name + ".stl")).write_bytes(encode(records))
    else:
        if not 1 <= args.subdivisions <= math.isqrt((2**32 - 1) // 12):
            parser.error("N must be positive and 12*N*N must fit a uint32")
        write_cube(args.output, args.subdivisions)


if __name__ == "__main__":
    main()
