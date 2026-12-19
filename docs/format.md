# Binary STL and report contract

## Input bytes

Seamcheck accepts the fixed-record binary STL layout. Integers and IEEE 754
binary32 values are little-endian. The file must contain exactly `84 + 50 × N`
bytes. Headers beginning with `solid` are valid. The reader uses the byte layout
and never guesses the format from a filename, an extension or that word.

| File offset | Bytes | Meaning |
| ---: | ---: | --- |
| 0 | 80 | Opaque header, ignored |
| 80 | 4 | Unsigned 32-bit triangle count `N` |
| 84 | 50 × N | Consecutive facet records, in file order |

| Offset within a facet | Bytes | Meaning |
| ---: | ---: | --- |
| 0 | 12 | Stored normal, three binary32 components |
| 12 | 12 | Vertex A, three binary32 coordinates |
| 24 | 12 | Vertex B |
| 36 | 12 | Vertex C |
| 48 | 2 | Unsigned 16-bit attribute word |

Every nonzero attribute increments `attributes_nonzero`. The word does not change
record length. No color convention is assumed. ASCII STL, incomplete records,
extra payloads and non-finite coordinates are rejected. A non-finite stored normal
is a reportable defect on an otherwise readable triangle. The reader allocates
for decoded data in blocks and waits for EOF on stdin to check for trailing bytes.

For example, a single triangle with normal +Z and vertices at the origin, +X and
+Y can be written with Python's standard library.

```python
import struct
from pathlib import Path

header = struct.pack("<80sI", b"one triangle", 1)
record = struct.pack("<12fH", 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0)
Path("build/one.stl").write_bytes(header + record)
```

After `make`, run the snippet in the project root and use
`./build/seamcheck --json build/one.stl`. The area is 0.5, there are three
boundary edges, and both consistency flags are true.

## Geometry

`schema_version` is 1. The [schema](report.schema.json) lists the output fields.
Counts and facet references are integers. A facet number starts at **1** in
file order. The corresponding byte offset is `84 + 50 × (facet − 1)`.

- `triangles` is the declared count, including duplicate and degenerate records.
- `bounds` provides `min`, `max` and `extent` in X, Y, Z order over **all** vertices
  in the file. Empty input with a zero-count header has `bounds: null`.
- `surface_area` sums half the magnitude of `(B − A) × (C − A)` for each record.
  Repeated records contribute repeatedly. Area is expressed in squared model units.
- `degenerate_triangles` counts exact zero-area faces. The reader widens input to
  binary64. For a nearly cancelled cross-product component it sums six signed
  products with error-free additions. There is no small-area cutoff.
- `duplicate_triangles` counts extra copies of each nondegenerate vertex triple,
  independent of cyclic order or reversal. Three copies contribute two duplicates.

## Topology

Degenerate faces take no part in topology or normal-direction checks. Duplicate
faces stay in the topology so overused edges remain observable. Vertices match
only when all three finite coordinates are equal. Positive and negative zero match.
Two nearby values separated by one representable step remain distinct.

- `vertices` and `edges` count unique indexed points and undirected segments.
- `boundary_edges` have one incident face. `nonmanifold_edges` have more than two.
- `nonmanifold_vertices` counts each vertex once if it touches an overused edge or its
  incident triangles form more than one connected fan. For a fan, triangles connect
  through edges that include the vertex. An ordinary open boundary can have one
  fan and is permitted by this local test.
- `components` counts groups of faces connected by shared edges. All faces at an
  overused edge connect. A point contact alone cannot connect two components.
  `largest_component_triangles` is zero when there are no usable faces.
- `winding_conflicts` counts exactly two incident faces traversing a shared edge in
  the same direction. `winding_consistent` requires at least one usable face,
  zero conflicts and zero overused edges. Boundary edges impose no constraint.
- `watertight` requires at least one triangle, no degenerates, no duplicates,
  no boundary or overused edges, and no singular vertices. Separate closed shells
  are allowed. Reversing a face alone changes winding and preserves closure.

A coordinate match cannot establish that surfaces avoid intersecting, that separate
shells have the intended nesting, or that a surface encloses a nonzero volume.
Intersection and containment tests are outside this report.

## Stored normals

`normals` partitions records by the following precedence. Angular comparisons
use the geometric normal derived from vertex order.

| Field | Rule |
| --- | --- |
| `unchecked` | Degenerate triangle, regardless of its stored normal |
| `nonfinite` | Any NaN or infinite component |
| `missing` | All three components are zero |
| `aligned` | Angle from the geometric normal is at most 1° |
| `opposed` | Angle is at least 179° |
| `skewed` | Remaining directions |

`nonunit` additionally counts finite nonzero checked normals whose length differs
from 1 by more than 0.0001. It overlaps the last three direction categories.
`normals_consistent` requires a nonempty file, every triangle aligned and zero
nonunit normals. A completely inward shell with matching stored normals can pass.
`clean` is the conjunction of `watertight`, `winding_consistent` and `normals_consistent`.

## Finding a problem in the source

`sample_limit` applies separately to each example kind and to the list of component
samples. `component_samples` lists components by their first original facet, with
`first_facet` and `triangles` for each. `examples` records an issue `kind` and a
representative `facet`. Edge examples give canonical `start` and `end` coordinates.
Singular vertices give `start` alone. Examples for topological issues follow sorted
geometric keys. Stored-normal and degenerate examples follow input order. A limit
of zero leaves both lists empty while all aggregate metrics remain available.
