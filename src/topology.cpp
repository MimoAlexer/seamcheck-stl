#include "mesh.hpp"

#include <algorithm>
#include <numeric>
#include <tuple>
#include <utility>

namespace seamcheck::detail {
namespace {

class DisjointSets {
public:
    explicit DisjointSets(std::size_t n) : parent_(n), size_(n, 1) {
        std::iota(parent_.begin(), parent_.end(), Index{0});
    }
    Index root(Index x) {
        while (parent_[x] != x) {
            parent_[x] = parent_[parent_[x]];
            x = parent_[x];
        }
        return x;
    }
    void join(Index a, Index b) {
        a = root(a);
        b = root(b);
        if (a == b) return;
        if (size_[a] < size_[b]) std::swap(a, b);
        parent_[b] = a;
        size_[a] += size_[b];
    }
    [[nodiscard]] Index size_of_root(Index root_id) const { return size_[root_id]; }

private:
    std::vector<Index> parent_;
    std::vector<Index> size_;
};

// Input consists of independent records. Assign a common vertex ID to exact
// matches and scatter the IDs back to the original face order.
std::vector<Point> index_vertices(Mesh& mesh) {
    auto& corners = mesh.corners;
    std::sort(corners.begin(), corners.end(), [](const Corner& a, const Corner& b) {
        return a.point < b.point;
    });
    std::vector<Point> points;
    points.reserve(mesh.faces.size() / 2 + 2);
    for (const Corner& corner : corners) {
        if (points.empty() || corner.point != points.back()) points.push_back(corner.point);
        mesh.faces[corner.id / 3].vertices[corner.id % 3] = static_cast<Index>(points.size() - 1);
    }
    std::vector<Corner>().swap(corners);
    return points;
}

void count_duplicates(const std::vector<Face>& faces, Report& report) {
    // Canonicalize a copy so that rotation and reversal do not hide duplicates.
    auto keys = faces;
    for (auto& key : keys) std::sort(key.vertices.begin(), key.vertices.end());
    std::sort(keys.begin(), keys.end(), [](const Face& a, const Face& b) {
        return std::tie(a.vertices, a.record) < std::tie(b.vertices, b.record);
    });
    for (std::size_t i = 1; i < keys.size(); ++i) {
        if (keys[i - 1].vertices == keys[i].vertices) {
            ++report.duplicate_triangles;
            report.sample(Issue::duplicate, {keys[i].record});
        }
    }
}

struct EdgeUse {
    Index low;
    Index high;
    Index corner; // Corner at the start of the directed edge.
};

std::vector<EdgeUse> sorted_edges(const std::vector<Face>& faces) {
    std::vector<EdgeUse> edges;
    edges.reserve(faces.size() * 3);
    for (Index i = 0; i < faces.size(); ++i) {
        const auto& v = faces[i].vertices;
        for (Index local = 0; local < 3; ++local) {
            const auto a = v[local];
            const auto b = v[(local + 1) % 3];
            edges.push_back({std::min(a, b), std::max(a, b), 3 * i + local});
        }
    }
    std::sort(edges.begin(), edges.end(), [](const EdgeUse& a, const EdgeUse& b) {
        return std::tie(a.low, a.high, a.corner) < std::tie(b.low, b.high, b.corner);
    });
    return edges;
}

// Return the two corner IDs ordered by vertex ID. Their order in the
// original triangle gives the direction of traversal around that triangle.
struct Endpoints {
    Index low_corner;
    Index high_corner;
    bool forward;
};

Endpoints endpoints(EdgeUse edge, const std::vector<Face>& faces) {
    const Index start = edge.corner;
    const Index next = (start % 3 == 2) ? start - 2 : start + 1;
    const bool forward = faces[start / 3].vertices[start % 3] == edge.low;
    return forward ? Endpoints{start, next, true} : Endpoints{next, start, false};
}

void visit_edges(const std::vector<Face>& faces, const std::vector<Point>& points,
                 DisjointSets& components, DisjointSets& fans,
                 std::vector<bool>& singular, Report& report) {
    const auto edges = sorted_edges(faces);
    for (std::size_t begin = 0; begin < edges.size();) {
        const EdgeUse first = edges[begin];
        const auto a = endpoints(first, faces);
        std::size_t end = begin + 1;
        bool same_direction = false;
        while (end < edges.size() && edges[end].low == first.low && edges[end].high == first.high) {
            const auto b = endpoints(edges[end], faces);
            // Component adjacency and local vertex adjacency are different:
            // only corners touching this edge belong to the same fan at its ends.
            components.join(first.corner / 3, edges[end].corner / 3);
            fans.join(a.low_corner, b.low_corner);
            fans.join(a.high_corner, b.high_corner);
            same_direction = a.forward == b.forward;
            ++end;
        }

        const auto degree = end - begin;
        ++report.edges;
        const Sample example{faces[first.corner / 3].record, points[first.low], points[first.high]};
        if (degree == 1) {
            ++report.boundary_edges;
            report.sample(Issue::boundary_edge, example);
        } else if (degree > 2) {
            ++report.nonmanifold_edges;
            singular[first.low] = singular[first.high] = true;
            report.sample(Issue::nonmanifold_edge, example);
        } else if (same_direction) {
            ++report.winding_conflicts;
            report.sample(Issue::winding_conflict, example);
        }
        begin = end;
    }
}

void count_singular_vertices(const std::vector<Face>& faces, const std::vector<Point>& points,
                             DisjointSets& fans, std::vector<bool>& singular, Report& report) {
    // With edge degrees <= 2 a connected link is a single cycle or path.
    // A disconnected link catches the "two shells pinched at one vertex" case.
    std::vector<Index> first(points.size(), UINT32_MAX);
    for (Index i = 0; i < faces.size(); ++i) {
        for (Index local = 0; local < 3; ++local) {
            const Index v = faces[i].vertices[local];
            const Index corner = 3 * i + local;
            if (first[v] == UINT32_MAX) {
                first[v] = corner;
            } else if (fans.root(first[v]) != fans.root(corner)) {
                singular[v] = true;
            }
        }
    }
    for (Index v = 0; v < points.size(); ++v) {
        if (singular[v]) {
            ++report.nonmanifold_vertices;
            report.sample(Issue::nonmanifold_vertex, {faces[first[v] / 3].record, points[v]});
        }
    }
}

void summarize_components(const std::vector<Face>& faces, DisjointSets& sets, Report& report) {
    std::vector<bool> seen(faces.size(), false);
    for (Index i = 0; i < faces.size(); ++i) {
        const Index root = sets.root(i);
        if (seen[root]) continue;
        seen[root] = true;
        ++report.components;
        const Index count = sets.size_of_root(root);
        report.largest_component_triangles = std::max(report.largest_component_triangles, count);
        if (report.component_samples.size() < report.sample_limit) {
            report.component_samples.push_back({faces[i].record, count});
        }
    }
}

} // namespace

void analyze_topology(Mesh mesh, Report& report) {
    if (mesh.faces.empty()) return;
    const auto points = index_vertices(mesh);
    report.vertices = static_cast<Index>(points.size());
    count_duplicates(mesh.faces, report);

    DisjointSets components(mesh.faces.size());
    DisjointSets fans(mesh.faces.size() * 3);
    std::vector<bool> singular(points.size(), false);
    visit_edges(mesh.faces, points, components, fans, singular, report);
    count_singular_vertices(mesh.faces, points, fans, singular, report);
    summarize_components(mesh.faces, components, report);
}

} // namespace seamcheck::detail
