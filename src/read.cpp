#include "mesh.hpp"

#include <algorithm>
#include <array>
#include <bit>
#include <climits>
#include <cmath>
#include <istream>
#include <limits>
#include <numbers>
#include <string>
#include <utility>

namespace seamcheck {
namespace {

static_assert(CHAR_BIT == 8 && sizeof(float) == 4 && std::numeric_limits<float>::is_iec559);
static_assert(sizeof(double) == 8 && std::numeric_limits<double>::is_iec559);

using Byte = unsigned char;
using Vector = std::array<double, 3>;

Index u32(const Byte* p) {
    return Index{p[0]} | (Index{p[1]} << 8) | (Index{p[2]} << 16) | (Index{p[3]} << 24);
}

Point point(const Byte* p) {
    Point value{};
    for (std::size_t i = 0; i < 3; ++i) {
        value[i] = std::bit_cast<float>(u32(p + i * 4));
        if (value[i] == 0) value[i] = 0; // Canonicalize signed zero.
    }
    return value;
}

bool finite(const Point& p) {
    return std::isfinite(p[0]) && std::isfinite(p[1]) && std::isfinite(p[2]);
}

// A binary32 product is exact in binary64. Accumulate the six products using
// error-free TwoSum steps. The partials store roundoff from smallest to largest.
// In particular an exactly collinear triple cannot acquire a spurious normal.
double expanded_minor(const Point& a, const Point& b, const Point& c,
                      std::size_t i, std::size_t j) {
    const double terms[] = {
        double(a[i]) * b[j], double(b[i]) * c[j], double(c[i]) * a[j],
        -double(a[j]) * b[i], -double(b[j]) * c[i], -double(c[j]) * a[i]
    };
    double parts[6]{};
    std::size_t count = 0;
    for (double term : terms) {
        std::size_t next = 0;
        for (std::size_t k = 0; k < count; ++k) {
            const double x = parts[k];
            const double sum = term + x;
            const double approx_x = sum - term;
            const double residual = (term - (sum - approx_x)) + (x - approx_x);
            if (residual != 0) parts[next++] = residual;
            term = sum;
        }
        if (term != 0) parts[next++] = term;
        count = next;
    }
    double total = 0;
    for (std::size_t k = 0; k < count; ++k) total += parts[k];
    return total;
}

double minor(const Point& a, const Point& b, const Point& c, std::size_t i, std::size_t j) {
    const double p = (double(b[i]) - a[i]) * (double(c[j]) - a[j]);
    const double q = (double(b[j]) - a[j]) * (double(c[i]) - a[i]);
    const double diff = p - q;
    // This threshold selects a more accurate calculation, never a weld tolerance.
    if ((p == 0 && q == 0) || std::abs(diff) > 1e-4 * (std::abs(p) + std::abs(q))) {
        return diff;
    }
    return expanded_minor(a, b, c, i, j);
}

double length(const Vector& p) {
    // Even the squared cross product of finite binary32 coordinates fits binary64.
    return std::sqrt(p[0] * p[0] + p[1] * p[1] + p[2] * p[2]);
}

void inspect_normal(Report& r, Index record, const Point& normal,
                    const Vector& cross, double magnitude) {
    auto& n = r.normals;
    if (!finite(normal)) {
        ++n.nonfinite;
        r.sample(Issue::normal_nonfinite, {record});
        return;
    }
    const double norm = length({normal[0], normal[1], normal[2]});
    if (norm == 0) {
        ++n.missing;
        r.sample(Issue::normal_missing, {record});
        return;
    }
    if (std::abs(norm - 1) > 1e-4) {
        ++n.nonunit;
        r.sample(Issue::normal_nonunit, {record});
    }
    static const double threshold = std::cos(std::numbers::pi / 180);
    const double dot = normal[0] * cross[0] + normal[1] * cross[1] + normal[2] * cross[2];
    const double cosine = dot / (norm * magnitude);
    if (cosine >= threshold) {
        ++n.aligned;
    } else if (cosine <= -threshold) {
        ++n.opposed;
        r.sample(Issue::normal_opposed, {record});
    } else {
        ++n.skewed;
        r.sample(Issue::normal_skewed, {record});
    }
}

void add_point(Report& r, Index record, const Point& p) {
    if (!finite(p)) {
        throw InputError("facet " + std::to_string(record) + " has a non-finite vertex");
    }
    if (!r.bounds) r.bounds = Bounds{p, p};
    for (std::size_t axis = 0; axis < 3; ++axis) {
        r.bounds->min[axis] = std::min(p[axis], r.bounds->min[axis]);
        r.bounds->max[axis] = std::max(p[axis], r.bounds->max[axis]);
    }
}

void read_facet(const Byte* data, Index record, detail::Mesh& mesh, Report& r, double& error) {
    const Point a = point(data + 12);
    const Point b = point(data + 24);
    const Point c = point(data + 36);
    for (const auto& p : {a, b, c}) add_point(r, record, p);
    if (data[48] || data[49]) ++r.attributes_nonzero;

    const Vector cross{minor(a, b, c, 1, 2), minor(a, b, c, 2, 0), minor(a, b, c, 0, 1)};
    const double magnitude = length(cross);
    if (magnitude == 0) {
        ++r.degenerate_triangles;
        r.sample(Issue::degenerate, {record});
        return;
    }

    // Kahan summation reduces drift when tiny and large triangles are mixed.
    const double increment = magnitude * 0.5 - error;
    const double updated = r.surface_area + increment;
    error = (updated - r.surface_area) - increment;
    r.surface_area = updated;
    inspect_normal(r, record, point(data), cross, magnitude);
    mesh.faces.push_back({{}, record});
    for (const auto& p : {a, b, c}) {
        mesh.corners.push_back({p, static_cast<Index>(mesh.corners.size())});
    }
}

std::size_t read_bytes(std::istream& input, Byte* dest, std::size_t size) {
    input.read(reinterpret_cast<char*>(dest), static_cast<std::streamsize>(size));
    if (input.bad()) throw std::ios_base::failure("failed reading STL input");
    return static_cast<std::size_t>(input.gcount());
}

} // namespace

Report inspect(std::istream& input, Options options) {
    std::array<Byte, 84> header{};
    if (read_bytes(input, header.data(), header.size()) != header.size()) {
        throw InputError("expected an 84-byte binary STL header and triangle count");
    }
    Report report;
    report.sample_limit = options.samples;
    report.triangles = u32(header.data() + 80);
    if (report.triangles > std::min(options.limit, max_supported)) {
        throw InputError("declared count " + std::to_string(report.triangles)
                         + " exceeds the facet limit " + std::to_string(std::min(options.limit, max_supported))
                         + " (check binary STL format or --max-facets)");
    }

    // Only allocate for records actually read. A forged count in an 84-byte
    // file must not lead to a large reservation.
    detail::Mesh mesh;
    constexpr Index block_size = 1024;
    constexpr Index record_size = 50;
    std::array<Byte, block_size * record_size> buffer{};
    double area_error = 0;
    for (Index offset = 0; offset < report.triangles;) {
        const Index count = std::min(block_size, report.triangles - offset);
        const auto got = read_bytes(input, buffer.data(), count * record_size);
        if (got != count * record_size) {
            throw InputError("truncated binary STL at facet "
                             + std::to_string(offset + got / record_size + 1)
                             + " of " + std::to_string(report.triangles));
        }
        for (Index k = 0; k < count; ++k) {
            read_facet(buffer.data() + k * record_size, offset + k + 1, mesh, report, area_error);
        }
        offset += count;
    }
    if (input.peek() != std::char_traits<char>::eof()) {
        throw InputError("trailing bytes after the declared binary STL facets");
    }
    if (input.bad()) throw std::ios_base::failure("failed reading end of STL input");
    detail::analyze_topology(std::move(mesh), report);
    return report;
}

} // namespace seamcheck
