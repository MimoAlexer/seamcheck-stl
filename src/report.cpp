#include "seamcheck.hpp"

#include <iomanip>
#include <limits>
#include <ostream>

namespace seamcheck {
namespace {

template<typename T>
void triple(std::ostream& out, const std::array<T, 3>& p) {
    out << '[' << p[0] << ", " << p[1] << ", " << p[2] << ']';
}

std::array<double, 3> extent(const Bounds& bounds) {
    std::array<double, 3> result{};
    for (std::size_t i = 0; i < result.size(); ++i) {
        result[i] = double(bounds.max[i]) - bounds.min[i];
    }
    return result;
}

const char* yes(bool value) { return value ? "yes" : "no"; }

} // namespace

void write_json(std::ostream& out, const Report& r) {
    out << std::setprecision(std::numeric_limits<double>::max_digits10) << std::boolalpha;
    out << "{\n"
        << "  \"schema_version\": 1,\n"
        << "  \"clean\": " << r.clean() << ",\n"
        << "  \"watertight\": " << r.watertight() << ",\n"
        << "  \"winding_consistent\": " << r.winding_consistent() << ",\n"
        << "  \"normals_consistent\": " << r.normals_consistent() << ",\n"
        << "  \"triangles\": " << r.triangles << ",\n"
        << "  \"degenerate_triangles\": " << r.degenerate_triangles << ",\n"
        << "  \"duplicate_triangles\": " << r.duplicate_triangles << ",\n"
        << "  \"attributes_nonzero\": " << r.attributes_nonzero << ",\n"
        << "  \"bounds\": ";
    if (r.bounds) {
        out << "{\"min\": ";
        triple(out, r.bounds->min);
        out << ", \"max\": ";
        triple(out, r.bounds->max);
        out << ", \"extent\": ";
        triple(out, extent(*r.bounds));
        out << '}';
    } else {
        out << "null";
    }
    out << ",\n  \"surface_area\": " << r.surface_area << ",\n"
        << "  \"vertices\": " << r.vertices << ",\n"
        << "  \"edges\": " << r.edges << ",\n"
        << "  \"boundary_edges\": " << r.boundary_edges << ",\n"
        << "  \"nonmanifold_edges\": " << r.nonmanifold_edges << ",\n"
        << "  \"nonmanifold_vertices\": " << r.nonmanifold_vertices << ",\n"
        << "  \"winding_conflicts\": " << r.winding_conflicts << ",\n"
        << "  \"components\": " << r.components << ",\n"
        << "  \"largest_component_triangles\": " << r.largest_component_triangles << ",\n"
        << "  \"normals\": {\n"
        << "    \"aligned\": " << r.normals.aligned << ", \"opposed\": " << r.normals.opposed
        << ", \"skewed\": " << r.normals.skewed << ",\n"
        << "    \"missing\": " << r.normals.missing << ", \"nonfinite\": " << r.normals.nonfinite
        << ", \"nonunit\": " << r.normals.nonunit << ", \"unchecked\": " << r.degenerate_triangles
        << "\n  },\n"
        << "  \"sample_limit\": " << r.sample_limit << ",\n"
        << "  \"component_samples\": [";
    const char* separator = "";
    for (const auto& component : r.component_samples) {
        out << separator << "{\"first_facet\": " << component.first_facet
            << ", \"triangles\": " << component.triangles << '}';
        separator = ", ";
    }
    out << "],\n  \"examples\": [";
    separator = "";
    for (std::size_t i = 0; i < r.examples.size(); ++i) {
        for (const auto& item : r.examples[i]) {
            out << separator << "\n    {\"kind\": \"" << issue_names[i]
                << "\", \"facet\": " << item.facet;
            if (item.start) {
                out << ", \"start\": ";
                triple(out, *item.start);
            }
            if (item.end) {
                out << ", \"end\": ";
                triple(out, *item.end);
            }
            out << '}';
            separator = ",";
        }
    }
    if (*separator) out << "\n  ";
    out << "]\n}\n";
}

void write_text(std::ostream& out, const Report& r) {
    out << std::setprecision(9);
    out << "Seamcheck  /  binary STL  /  " << (r.clean() ? "CLEAN" : "REVIEW") << "\n\n"
        << "Watertight           " << yes(r.watertight()) << '\n'
        << "Consistent winding   " << yes(r.winding_consistent()) << '\n'
        << "Consistent normals   " << yes(r.normals_consistent()) << "\n\n"
        << "Triangles            " << r.triangles << "  (" << r.degenerate_triangles
        << " degenerate, " << r.duplicate_triangles << " duplicate)\n"
        << "Components           " << r.components << "  (largest " << r.largest_component_triangles
        << " triangles)\n"
        << "Vertices             " << r.vertices << "  (" << r.nonmanifold_vertices << " nonmanifold)\n"
        << "Edges                " << r.edges << "  (" << r.boundary_edges << " boundary, "
        << r.nonmanifold_edges << " nonmanifold)\n"
        << "Winding conflicts    " << r.winding_conflicts << '\n'
        << "Nonzero attributes   " << r.attributes_nonzero << "\n\n";
    if (r.bounds) {
        out << "Bounds min           ";
        triple(out, r.bounds->min);
        out << "\nBounds max           ";
        triple(out, r.bounds->max);
        out << "\nExtent               ";
        triple(out, extent(*r.bounds));
        out << '\n';
    } else {
        out << "Bounds               empty\n";
    }
    out << "Surface area         " << r.surface_area << "\n\n"
        << "Stored normals       " << r.normals.aligned << " aligned, " << r.normals.opposed
        << " opposed, " << r.normals.skewed << " skewed\n"
        << "                     " << r.normals.missing << " missing, " << r.normals.nonfinite
        << " nonfinite, " << r.degenerate_triangles << " unchecked\n"
        << "                     " << r.normals.nonunit << " nonunit among directional normals\n";

    if (r.components > 1 && !r.component_samples.empty()) {
        out << "\nComponents by first facet (showing " << r.component_samples.size()
            << " of " << r.components << ")\n";
        for (const auto& component : r.component_samples) {
            out << "  #" << component.first_facet << "  " << component.triangles << " triangles\n";
        }
    }
    bool heading = false;
    for (std::size_t i = 0; i < r.examples.size(); ++i) {
        for (const auto& item : r.examples[i]) {
            if (!heading) {
                out << "\nExamples (up to " << r.sample_limit << " per issue, facets start at 1)\n";
                heading = true;
            }
            out << "  " << std::left << std::setw(22) << issue_names[i] << " #" << item.facet;
            if (item.start) {
                out << "  ";
                triple(out, *item.start);
            }
            if (item.end) {
                out << " to ";
                triple(out, *item.end);
            }
            out << '\n';
        }
    }
}

} // namespace seamcheck
