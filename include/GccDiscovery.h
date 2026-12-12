#pragma once

#include <filesystem>
#include <string>
#include <string_view>
#include <vector>

namespace crucible {

struct GccDiscovery {
    bool found = false;
    std::filesystem::path compiler;
    std::string version;
    std::string targetTriple;
    std::vector<std::filesystem::path> includeDirs;
    std::string error;
};

// Locate g++/gcc on PATH and query its implicit C++ include search list.
GccDiscovery discoverGccFromPath();

// Query a specific compiler path.
GccDiscovery discoverGcc(const std::filesystem::path& compiler);

// All compiler paths found on PATH, in PATH order.
std::vector<std::filesystem::path> gccCandidatesFromPath();

// Query the compiler's real predefined macros for a C++ standard. When
// standardLibrary is true, include bits/c++config.h so libstdc++ feature
// macros (for example __GLIBCXX__ and _GLIBCXX_USE_CXX11_ABI) are included.
std::string queryPredefinedMacros(const std::filesystem::path& compiler,
                                  std::string_view standard,
                                  bool standardLibrary,
                                  std::string& error);

} // namespace crucible
