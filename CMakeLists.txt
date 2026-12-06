cmake_minimum_required(VERSION 3.16)
project(OrderBookEngine LANGUAGES CXX)

# C++17 exactly: -std=c++17, not -std=gnu++17.
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# Every configuration builds with exactly -O2 -Wall (added per target below).
# CMake's per-configuration defaults would add -O3 -DNDEBUG (Release) or -g
# (Debug); clear them so a build type can never change the flags. main.cpp
# relies on assert(), and benchmarks.md was measured at -O2.
foreach(config DEBUG RELEASE RELWITHDEBINFO MINSIZEREL)
    set(CMAKE_CXX_FLAGS_${config} "")
endforeach()

set(PROGRAMS
    ob:main.cpp:orderbook.cpp
    brute:brute.cpp
    gen:gen.cpp
    gen_deep:gen_deep.cpp
    sim:sim.cpp:orderbook.cpp
    book_test:book_test.cpp:orderbook.cpp
)

foreach(entry IN LISTS PROGRAMS)
    string(REPLACE ":" ";" parts "${entry}")
    list(POP_FRONT parts name)
    add_executable(${name} ${parts})
    target_compile_options(${name} PRIVATE -O2 -Wall)
    # Put executables directly in the build folder. The generator expression
    # stops multi-config generators from adding a per-config subfolder.
    set_target_properties(${name} PROPERTIES
        RUNTIME_OUTPUT_DIRECTORY "$<1:${CMAKE_BINARY_DIR}>")
endforeach()
