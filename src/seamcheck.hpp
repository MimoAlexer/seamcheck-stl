#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <iosfwd>
#include <optional>
#include <stdexcept>
#include <string_view>
#include <vector>

namespace seamcheck {

using Index = std::uint32_t;
using Point = std::array<float, 3>;

// Corner IDs, vertex IDs and face IDs must all fit in Index.
inline constexpr Index max_supported = UINT32_MAX / 3;
inline constexpr Index default_limit = 2'000'000;
inline constexpr Index max_samples = 50;
inline constexpr Index default_samples = 3;

struct Options {
    Index limit = default_limit;
    Index samples = default_samples;
};

class InputError : public std::runtime_error {
public:
    using std::runtime_error::runtime_error;
};

struct Bounds {
    Point min;
    Point max;
};

struct Normals {
    // The first five counts partition nondegenerate triangles.
    Index aligned = 0;
    Index opposed = 0;
    Index skewed = 0;
    Index missing = 0;
    Index nonfinite = 0;
    Index nonunit = 0; // Overlaps the three direction counts.
};

enum class Issue : std::size_t {
    degenerate, duplicate, boundary_edge, nonmanifold_edge, nonmanifold_vertex,
    winding_conflict, normal_missing, normal_nonfinite, normal_nonunit,
    normal_opposed, normal_skewed, count
};

inline constexpr std::array<std::string_view, static_cast<std::size_t>(Issue::count)> issue_names{
    "degenerate", "duplicate", "boundary_edge", "nonmanifold_edge", "nonmanifold_vertex",
    "winding_conflict", "normal_missing", "normal_nonfinite", "normal_nonunit",
    "normal_opposed", "normal_skewed"
};

struct Sample {
    Index facet; // One-based position in the original file.
    std::optional<Point> start = {};
    std::optional<Point> end = {};
};

struct Component {
    Index first_facet;
    Index triangles;
};

struct Report {
    Index triangles = 0;
    Index attributes_nonzero = 0;
    Index degenerate_triangles = 0;
    Index duplicate_triangles = 0;
    std::optional<Bounds> bounds;
    double surface_area = 0;

    Index vertices = 0;
    Index edges = 0;
    Index boundary_edges = 0;
    Index nonmanifold_edges = 0;
    Index nonmanifold_vertices = 0;
    Index winding_conflicts = 0;
    Index components = 0;
    Index largest_component_triangles = 0;
    Normals normals;
    std::vector<Component> component_samples;
    std::array<std::vector<Sample>, issue_names.size()> examples;
    Index sample_limit = default_samples;

    void sample(Issue issue, Sample item) {
        auto& values = examples[static_cast<std::size_t>(issue)];
        if (values.size() < sample_limit) values.push_back(item);
    }

    [[nodiscard]] bool watertight() const {
        return triangles > 0 && degenerate_triangles == 0 && duplicate_triangles == 0
            && boundary_edges == 0 && nonmanifold_edges == 0 && nonmanifold_vertices == 0;
    }
    [[nodiscard]] bool winding_consistent() const {
        return triangles > degenerate_triangles && winding_conflicts == 0 && nonmanifold_edges == 0;
    }
    [[nodiscard]] bool normals_consistent() const {
        return triangles > 0 && normals.aligned == triangles && normals.nonunit == 0;
    }
    [[nodiscard]] bool clean() const {
        return watertight() && winding_consistent() && normals_consistent();
    }
};

Report inspect(std::istream& input, Options options = {});
void write_json(std::ostream& output, const Report& report);
void write_text(std::ostream& output, const Report& report);

} // namespace seamcheck
