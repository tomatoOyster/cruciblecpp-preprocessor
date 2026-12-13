#include "GccProfile.h"

#include "GccHasTables.h"

#include <algorithm>
#include <cctype>
#include <sstream>
#include <unordered_set>
#include <utility>

#include "GccProfileData.inc"
#include "GccProfileDataGcc13.inc"
#include "GccProfileDataGcc14.inc"

namespace crucible {
namespace {

std::string lowerAscii(std::string value) {
    std::transform(value.begin(), value.end(), value.begin(),
                   [](unsigned char c) {
                       return static_cast<char>(std::tolower(c));
                   });
    return value;
}

std::string normalizeStandard(std::string standard) {
    if (standard == "c++0x") return "c++11";
    if (standard == "c++1y") return "c++14";
    if (standard == "c++1z") return "c++17";
    if (standard == "c++2a") return "c++20";
    if (standard == "c++2b") return "c++23";
    if (standard == "c++2c") return "c++26";
    return standard;
}

std::string_view profileTextFor(int major, std::string_view standard) {
    const bool cxx11 = standard == "c++11";
    const bool cxx14 = standard == "c++14";
    const bool cxx17 = standard == "c++17";
    if (major == 13) {
        if (cxx11) return kGccProfileGcc13Cxx11Text;
        if (cxx14) return kGccProfileGcc13Cxx14Text;
        if (cxx17) return kGccProfileGcc13Cxx17Text;
        if (standard == "c++23") return kGccProfileGcc13Cxx23Text;
        if (standard == "c++26") return kGccProfileGcc13Cxx26Text;
        return kGccProfileGcc13Cxx20Text;
    }
    if (major == 14) {
        if (cxx11) return kGccProfileGcc14Cxx11Text;
        if (cxx14) return kGccProfileGcc14Cxx14Text;
        if (cxx17) return kGccProfileGcc14Cxx17Text;
        if (standard == "c++23") return kGccProfileGcc14Cxx23Text;
        if (standard == "c++26") return kGccProfileGcc14Cxx26Text;
        return kGccProfileGcc14Cxx20Text;
    }
    if (cxx11) return kGccProfileCxx11Text;
    if (cxx14) return kGccProfileCxx14Text;
    if (cxx17) return kGccProfileCxx17Text;
    if (standard == "c++23") return kGccProfileCxx23Text;
    if (standard == "c++26") return kGccProfileCxx26Text;
    return kGccProfileCxx20Text;
}

bool endsWith(std::string_view value, std::string_view suffix) {
    return value.size() >= suffix.size() &&
           value.compare(value.size() - suffix.size(), suffix.size(), suffix) == 0;
}

bool isStandardLibraryMacro(std::string_view name) {
    if (name.rfind("__GLIBCXX", 0) != 0 &&
        name.rfind("_GLIBCXX_", 0) != 0) {
        return false;
    }
    // bits/c++config.h include guards must not be predefined, otherwise the
    // real config header is skipped on the first #include.
    return !endsWith(name, "_H") && !endsWith(name, "_INCLUDED") &&
           !endsWith(name, "_DEFINES");
}

std::string appendUniqueMacros(std::string base, std::string_view extra,
                               bool standardLibrary = false) {
    if (extra.empty()) return base;
    std::unordered_set<std::string> names;
    auto collect = [&](std::string_view text) {
        std::istringstream stream{std::string(text)};
        std::string line;
        while (std::getline(stream, line)) {
            if (!line.empty() && line.back() == '\r') line.pop_back();
            if (line.rfind("#define ", 0) != 0) continue;
            std::size_t begin = 8;
            std::size_t end = begin;
            while (end < line.size() && line[end] != ' ' &&
                   line[end] != '(' && line[end] != '\t') {
                ++end;
            }
            if (end > begin) names.insert(line.substr(begin, end - begin));
        }
    };
    collect(base);
    std::istringstream stream{std::string(extra)};
    std::string line;
    bool appended = false;
    while (std::getline(stream, line)) {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        if (line.rfind("#define ", 0) != 0) continue;
        std::size_t begin = 8;
        std::size_t end = begin;
        while (end < line.size() && line[end] != ' ' &&
               line[end] != '(' && line[end] != '\t') {
            ++end;
        }
        if (end <= begin) continue;
        const std::string name = line.substr(begin, end - begin);
        if (standardLibrary && !isStandardLibraryMacro(name)) continue;
        if (names.insert(name).second) {
            if (!base.empty() && base.back() != '\n') base.push_back('\n');
            base += line;
            base.push_back('\n');
            appended = true;
        }
    }
    (void)appended;
    return base;
}

} // namespace

std::string gccPlatformFromTarget(std::string_view targetTriple) {
    const std::string target = lowerAscii(std::string(targetTriple));
    const bool arm64 = target.find("aarch64") != std::string::npos ||
                       target.find("arm64") != std::string::npos;
    if (target.find("mingw") != std::string::npos ||
        target.find("windows") != std::string::npos ||
        target.find("msvc") != std::string::npos) {
        return arm64 ? "windows-arm64" : "windows-x64";
    }
    if (target.find("linux") != std::string::npos) {
        return arm64 ? "linux-arm64" : "linux-x64";
    }
    if (target.find("darwin") != std::string::npos ||
        target.find("apple") != std::string::npos) {
        return arm64 ? "macos-arm64" : "macos-x64";
    }
    return "unknown";
}

std::string gccAbiFromTarget(std::string_view targetTriple) {
    const std::string target = lowerAscii(std::string(targetTriple));
    if (target.find("mingw") != std::string::npos ||
        target.find("windows") != std::string::npos) {
        return "mingw64";
    }
    if (target.find("linux") != std::string::npos) {
        return "sysv";
    }
    if (target.find("darwin") != std::string::npos ||
        target.find("apple") != std::string::npos) {
        return "darwin";
    }
    return "unknown";
}

GccProfile makeGccProfile(int major, std::string_view standard,
                          std::string version, std::string targetTriple,
                          std::vector<std::filesystem::path> includeDirs,
                          std::string predefinedMacros,
                          std::string standardLibraryMacros) {
    GccProfile profile;
    profile.major = (major == 13 || major == 14) ? major : 15;
    profile.standard =
        normalizeStandard(standard.empty() ? "c++20" : std::string(standard));
    profile.version = std::move(version);
    profile.targetTriple = std::move(targetTriple);
    profile.standardLibraryMacrosText = std::move(standardLibraryMacros);
    const std::string staticMacros(profileTextFor(profile.major, profile.standard));
    profile.predefinedMacrosText =
        predefinedMacros.empty() ? staticMacros : std::move(predefinedMacros);
    profile.predefinedMacrosText = appendUniqueMacros(
        std::move(profile.predefinedMacrosText), profile.standardLibraryMacrosText,
        true);
    profile.includeDirs = std::move(includeDirs);

    if (profile.targetTriple.empty()) {
#ifdef _WIN32
        profile.targetTriple = "x86_64-w64-mingw32";
        profile.platform = "windows-x64";
        profile.abi = "mingw64";
#else
        profile.platform = "unknown";
        profile.abi = "unknown";
#endif
    } else {
        profile.platform = gccPlatformFromTarget(profile.targetTriple);
        profile.abi = gccAbiFromTarget(profile.targetTriple);
    }
    return profile;
}

bool GccProfile::builtinAvailable(std::string_view name) const {
    return gccBuiltinValue(name, major) != 0;
}

int GccProfile::builtinValue(std::string_view name) const {
    return gccBuiltinValue(name, major);
}

bool GccProfile::attributeAvailable(std::string_view name) const {
    return gccAttributeAvailable(name, major);
}

int GccProfile::cppAttributeValue(std::string_view name,
                                  std::string_view standard) const {
    return gccCppAttributeValue(name, standard, major);
}

bool GccProfile::featureAvailable(std::string_view name, bool extension,
                                  std::string_view standard) const {
    return gccFeatureAvailable(name, extension, standard, major);
}

std::string GccProfile::summary() const {
    std::ostringstream stream;
    stream << "GCC " << (version.empty() ? std::to_string(major) + ".x" : version)
           << " target=" << (targetTriple.empty() ? "unknown" : targetTriple)
           << " platform=" << (platform.empty() ? "unknown" : platform)
           << " abi=" << (abi.empty() ? "unknown" : abi)
           << " stdlib=" << standardLibrary
           << " std=" << standard;
    return stream.str();
}

} // namespace crucible
