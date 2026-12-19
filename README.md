# Seamcheck

A native C++20 CLI that inspects one binary STL mesh and writes a text or JSON report.
It separates three questions that are easy to conflate. Is the surface closed? Do
neighboring triangles agree on winding? Do the normals in the file match their triangles?

A cube with one triangular facet flipped stays closed but has three winding conflicts. Two cubes
touching at a corner have no open edges, yet the shared vertex has two separate
fans of triangles. Both cases can be reproduced with the included fixture generator.

## Build and run

Use GNU Make and a C++20 compiler with a standard library. The CLI has no external
library dependencies. The tests, fixture generator and benchmark use Python 3.9+ and its
standard library. These commands run from the project root on Linux.

```sh
make -j2
make fixtures
./build/seamcheck fixtures/closed.stl
./build/seamcheck --json fixtures/open.stl > build/report.json
./build/seamcheck --json --samples 1 - < fixtures/broken.stl
make test
```

The first report starts with the following results.

```text
Seamcheck  /  binary STL  /  CLEAN

Watertight           yes
Consistent winding   yes
Consistent normals   yes

Triangles            12  (0 degenerate, 0 duplicate)
Components           1  (largest 12 triangles)
Vertices             8  (0 nonmanifold)
Edges                18  (0 boundary, 0 nonmanifold)
```

Compare the complete [text output](examples/closed.txt), [open cube JSON](examples/open.json)
and [broken cube JSON](examples/broken.json). See the [binary layout and report
definitions](docs/format.md) and [JSON Schema](docs/report.schema.json) for integrations.

## Use the result in a pipeline

```sh
./build/seamcheck --json --require-clean fixtures/closed.stl > build/checked.json
python3 -c 'import json; r=json.load(open("build/checked.json")); print(r["bounds"], r["components"])'
```

`--require-clean` keeps the full report on stdout and exits with status 1 when the
mesh needs review. Without that flag an inspection with findings succeeds. Parse
diagnostics go to stderr. Use a different path for redirection than the input file,
since the shell opens the output before running the program.

| Exit | Meaning |
| ---: | --- |
| 0 | Report produced, or help/version displayed |
| 1 | `--require-clean` was set and at least one check failed |
| 2 | Invalid command or option |
| 3 | Invalid binary STL, non-finite vertex, or declared count above the limit |
| 4 | File, stream or allocation failure |

```text
seamcheck [--json] [--require-clean] [--samples N] [--max-facets N] [--] FILE
```

- Use `-` for binary stdin. Use `--` before a name beginning with a dash.
- `--samples N` sets both the number of examples **per issue** and the number of
  components listed, from 0 to 50. The default is 3. Counts always cover the full mesh.
- `--max-facets N` caps the declared triangle count before allocation. The default
  is 2,000,000. Lower it for constrained environments. The index limit is 1,431,655,765.
- `--help` and `--version` describe the installed executable.

## Inspect the fixtures

| File under `fixtures/` | Triangles | Components | Boundary edges | Watertight | What to look for |
| --- | ---: | ---: | ---: | --- | --- |
| `closed.stl` | 12 | 1 | 0 | yes | Unit cube, area 6, bounds [0,0,0] to [1,1,1] |
| `open.stl` | 10 | 1 | 4 | no | Removed top, area 5 |
| `flipped.stl` | 12 | 1 | 0 | yes | 3 winding conflicts, 1 opposed normal |
| `broken.stl` | 14 | 1 | 0 | no | Duplicate, degenerate, inconsistent normals and 3 overused edges |
| `pair.stl` | 24 | 2 | 0 | yes | Two disjoint closed cubes |
| `pinch.stl` | 24 | 2 | 0 | no | One nonmanifold vertex at [1,1,1] |

`watertight` checks for a nonempty closed two-manifold without degenerate or duplicate
facets. `clean` additionally requires consistent winding and correctly directed unit
normals. The CLI uses exact coordinate matching. It does not detect intersections,
decide global inward versus outward orientation, infer physical units, repair geometry
or validate manufacturing suitability. The [format guide](docs/format.md) explains
how these choices affect empty, disconnected and damaged files.

## Reproduce the checks

```sh
make test
make fixtures
make examples
make test
python3 -B tools/meshes.py cube build/cube.stl --subdivisions 128
./build/seamcheck --require-clean build/cube.stl
make benchmark
```

`make fixtures` and `make examples` generate the synthetic inputs and regenerate the example reports.
The repository contains only text. The test target generates the six STL inputs
locally and checks their bytes against the [original hashes](tests/fixture_hashes.json).
The tests drive the executable through files and stdin. An independent graph
implementation checks 10 named and 32 seeded cases. A numerical reference computes exact rational
cross-product components for 4,000 generated triangles. Other tests cover malformed
records, byte order, near cancellation, binary32 extremes, abnormal normals,
component boundaries, status codes and the saved examples.

For additional checks on GCC/Linux run `UBSAN_OPTIONS=halt_on_error=1 make sanitize`.
When the environment blocks LeakSanitizer's process inspection, use
`ASAN_OPTIONS=detect_leaks=0 UBSAN_OPTIONS=halt_on_error=1 make sanitize` for
address and undefined-behavior checks. This was the configuration verified on the
cloud computer. Leak detection was unavailable there.

## Measured scaling

Each generated cube has `n` subdivisions per edge and `12 n²` triangles. The benchmark
launches a fresh CLI process with `--json --require-clean --samples 0` for each run.
It checks the topology, bounds and area against closed-form counts every time.
Input generation and Python validation are outside the timer. Startup, file reading,
analysis and output capture are inside. One warm-up per size precedes five measured runs.

| n | Triangles | Input bytes | Median wall time | Triangles/s |
| ---: | ---: | ---: | ---: | ---: |
| 16 | 3,072 | 153,684 | 3.35 ms | 917,149 |
| 64 | 49,152 | 2,457,684 | 30.81 ms | 1,595,574 |
| 128 | 196,608 | 9,830,484 | 136.14 ms | 1,444,182 |
| 256 | 786,432 | 39,321,684 | 586.88 ms | 1,340,032 |

Measured on a shared Linux x86-64 cloud host reporting AMD EPYC 9V74, with GCC
14.2.0, `-O3 -DNDEBUG` and Python 3.12.16. Expect cache and scheduling variation.
The largest case ranged from 538 to 719 ms. [Raw samples and input hashes](examples/benchmark.json)
are included. To collect a separate result, run the following command.

```sh
python3 -B tools/benchmark.py --json > build/my-benchmark.json
```

## Implementation

- [Reader](src/read.cpp) decodes fixed-size little-endian records in blocks, checks
  normals and accumulates area. A cancellation fallback uses exact binary32 products.
- [Topology](src/topology.cpp) sorts corners to index shared vertices, groups directed
  edge uses and tracks disjoint sets for both components and incident triangle fans.
  Runtime is `O(F log F)` and auxiliary memory is `O(F)` for `F` triangles.
- [Reporter](src/report.cpp) presents the same counters and status predicates in
  human-readable text and stable, versioned JSON. [CLI](src/main.cpp) owns argument
  validation and exit status.
