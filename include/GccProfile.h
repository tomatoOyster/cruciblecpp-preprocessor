#pragma once

#include <filesystem>
#include <string>
#include <string_view>
#include <vector>

namespace crucible {

// Unified description of the GCC configuration used for preprocessing.
//
// The profile separates:
//   * compiler identity (major/full version, target triple)
//   * target/platform/ABI and C++ standard library
//   * predefined macro and __has_* capability tables
//   * implicit system include directories
//
// Runtime discovery fills the target/include fields; static generated tables
// fill the versioned macro and capability fields. New GCC versions only need a
// new table/profile provider, not changes throughout the preprocessor.
struct GccProfile {
    int major = 15;
    std::string version;
    std::string targetTriple;
    std::string platform;
    std::string abi;
    std::string standard;
    std::string standardLibrary = "libstdc++";
    // Runtime compiler macros when available, otherwise the static table.
    std::string predefinedMacrosText;
    std::string standardLibraryMacrosText;
    std::vector<std::filesystem::path> includeDirs;

    bool builtinAvailable(std::string_view name) const;
    int builtinValue(std::string_view name) const;
    bool attributeAvailable(std::string_view name) const;
    int cppAttributeValue(std::string_view name,
                          std::string_view standard) const;
    bool featureAvailable(std::string_view name, bool extension,
                          std::string_view standard) const;

    std::string summary() const;
};

// Build a profile for a supported GCC major and C++ standard. Runtime fields
// are optional; the static profile is still usable when no compiler was found.
GccProfile makeGccProfile(int major, std::string_view standard,
                          std::string version = {},
                          std::string targetTriple = {},
                          std::vector<std::filesystem::path> includeDirs = {},
                          std::string predefinedMacros = {},
                          std::string standardLibraryMacros = {});

std::string gccPlatformFromTarget(std::string_view targetTriple);
std::string gccAbiFromTarget(std::string_view targetTriple);

} // namespace crucible
