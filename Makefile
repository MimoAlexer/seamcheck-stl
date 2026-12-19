CXX ?= c++
PYTHON ?= python3
BUILD ?= build
CXXFLAGS ?= -O3 -DNDEBUG
COMPILE_FLAGS := -std=c++20 -Wall -Wextra -Wpedantic -Wconversion -Wshadow -ffp-contract=off
BIN := $(BUILD)/seamcheck
SOURCES := src/main.cpp src/read.cpp src/topology.cpp src/report.cpp
OBJECTS := $(patsubst src/%.cpp,$(BUILD)/%.o,$(SOURCES))

.PHONY: all test benchmark sanitize fixtures examples clean help
all: $(BIN)

$(BUILD):
	mkdir -p $@

$(BUILD)/%.o: src/%.cpp | $(BUILD)
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) $(COMPILE_FLAGS) -MMD -MP -c $< -o $@

$(BIN): $(OBJECTS)
	$(CXX) $(CXXFLAGS) $(LDFLAGS) $^ $(LDLIBS) -o $@

-include $(OBJECTS:.o=.d)

test: $(BIN) fixtures
	SEAMCHECK_BIN="$(abspath $(BIN))" $(PYTHON) -B -m unittest discover -s tests -v

sanitize:
	$(MAKE) BUILD=build-sanitize CXXFLAGS="-O1 -g -D_GLIBCXX_ASSERTIONS -fsanitize=address,undefined -fno-omit-frame-pointer -fno-pie" LDFLAGS="-no-pie" test

fixtures:
	$(PYTHON) -B tools/meshes.py fixtures fixtures

examples: $(BIN) fixtures
	$(BIN) fixtures/closed.stl > examples/closed.txt
	$(BIN) --json fixtures/open.stl > examples/open.json
	$(BIN) --json fixtures/broken.stl > examples/broken.json

benchmark: $(BIN)
	$(PYTHON) -B tools/benchmark.py --binary $(BIN)

clean:
	rm -rf build build-sanitize

help:
	@echo "make             Build build/seamcheck"
	@echo "make test        Run the CLI tests"
	@echo "make sanitize    Run tests with GCC ASan and UBSan on Linux"
	@echo "make benchmark   Measure the CLI on generated meshes"
	@echo "make fixtures    Generate the six synthetic binary inputs"
	@echo "make examples    Regenerate committed inspection output"
	@echo "make clean       Remove default and sanitizer builds"
