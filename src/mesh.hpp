#pragma once

#include "seamcheck.hpp"

namespace seamcheck::detail {

struct Corner {
    Point point;
    Index id; // 3 * face + local index
};

struct Face {
    std::array<Index, 3> vertices;
    Index record;
};

struct Mesh {
    std::vector<Corner> corners;
    std::vector<Face> faces;
};

void analyze_topology(Mesh mesh, Report& report);

} // namespace seamcheck::detail
