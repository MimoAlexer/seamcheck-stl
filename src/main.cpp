#include "seamcheck.hpp"

#include <charconv>
#include <csignal>
#include <cstdio>
#include <fstream>
#include <iostream>
#include <locale>
#include <string>

#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

namespace {
using namespace seamcheck;
constexpr std::string_view version = "1.0.0";

void help() {
    std::cout <<
        "Seamcheck " << version << "   Inspect one binary STL mesh\n\n"
        "Usage   seamcheck [options] FILE\n"
        "        seamcheck [options] -      Read binary data from stdin\n\n"
        "  --json           Write a versioned JSON report to stdout\n"
        "  --require-clean  Return 1 for a mesh with findings, after reporting\n"
        "  --samples N      Examples per issue and component list length (0.."
        << max_samples << ", default " << default_samples << ")\n"
        "  --max-facets N   Reject a larger declared count (1.." << max_supported
        << ", default " << default_limit << ")\n"
        "  --               Treat remaining arguments as filenames\n"
        "  -h, --help       Print this help\n"
        "  --version        Print the version\n\n"
        "Exit    0 reported   1 failed cleanliness check   2 usage   3 invalid STL   4 I/O or memory\n"
        "Example seamcheck --json --require-clean part.stl > report.json\n";
}

struct Usage : std::runtime_error {
    using std::runtime_error::runtime_error;
};

Index number(std::string_view flag, std::string_view text, Index min, Index max) {
    Index result{};
    const auto end = text.data() + text.size();
    const auto parsed = std::from_chars(text.data(), end, result);
    if (parsed.ec != std::errc{} || parsed.ptr != end || result < min || result > max) {
        throw Usage(std::string(flag) + " expects an integer from " + std::to_string(min)
                    + " to " + std::to_string(max));
    }
    return result;
}

int run(int argc, char** argv) {
    Options options;
    bool json = false;
    bool require_clean = false;
    bool flags = true;
    const char* filename = nullptr;
    for (int i = 1; i < argc; ++i) {
        const std::string_view arg(argv[i]);
        if (flags && (arg == "--help" || arg == "-h")) {
            help();
            return 0;
        } else if (flags && arg == "--version") {
            std::cout << "seamcheck " << version << '\n';
            return 0;
        } else if (flags && arg == "--") {
            flags = false;
        } else if (flags && arg == "--json") {
            json = true;
        } else if (flags && arg == "--require-clean") {
            require_clean = true;
        } else if (flags && (arg == "--max-facets" || arg == "--samples")) {
            if (++i >= argc) throw Usage(std::string(arg) + " requires a value");
            if (arg == "--samples") {
                options.samples = number(arg, argv[i], 0, max_samples);
            } else {
                options.limit = number(arg, argv[i], 1, max_supported);
            }
        } else if (flags && arg.starts_with('-') && arg != "-") {
            throw Usage("unknown option " + std::string(arg));
        } else if (filename == nullptr) {
            filename = argv[i];
        } else {
            throw Usage("expected exactly one input file");
        }
    }
    if (filename == nullptr) throw Usage("missing binary STL input file or -");

    std::ifstream file;
    std::istream* input = &std::cin;
    if (std::string_view(filename) != "-") {
        file.open(filename, std::ios::binary);
        if (!file) throw std::runtime_error(std::string("cannot open ") + filename);
        input = &file;
    }
#ifdef _WIN32
    else if (_setmode(_fileno(stdin), _O_BINARY) == -1) {
        throw std::runtime_error("cannot set binary stdin mode");
    }
#endif
    const auto report = inspect(*input, options);
    if (json) write_json(std::cout, report);
    else write_text(std::cout, report);
    return require_clean && !report.clean() ? 1 : 0;
}

} // namespace

int main(int argc, char** argv) {
#ifdef SIGPIPE
    // Give closed pipes the same error status as other failed writes.
    std::signal(SIGPIPE, SIG_IGN);
#endif
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    std::cout.imbue(std::locale::classic());
    try {
        const int status = run(argc, argv);
        if (!std::cout.flush()) throw std::runtime_error("failed writing output");
        return status;
    } catch (const Usage& e) {
        std::cerr << "seamcheck: " << e.what() << "\nTry 'seamcheck --help'.\n";
        return 2;
    } catch (const seamcheck::InputError& e) {
        std::cerr << "seamcheck: " << e.what() << '\n';
        return 3;
    } catch (const std::bad_alloc&) {
        std::cerr << "seamcheck: insufficient memory for this mesh\n";
        return 4;
    } catch (const std::exception& e) {
        std::cerr << "seamcheck: " << e.what() << '\n';
        return 4;
    }
}
