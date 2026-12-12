#include "GccProfile.h"

#include "GccHasTables.h"

#include <algorithm>
#include <cctype>
#include <sstream>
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

std::string_view profileTextFor(int major, std::string_view standard) {
    const bool cxx11 = standard == "c++11";
    const bool cxx14 = standard == "c++14";
    const bool cxx17 = standard == "c++17";
    if (major == 13) {
        if (cxx11) return kGccProfileGcc13Cxx11Text;
        if (cxx14) return kGccProfileGcc13Cxx14Text;
        if (cxx17) return kGccProfileGcc13Cxx17Text;
        return kGccProfileGcc13Cxx20Text;
    }
    if (major == 14) {
        if (cxx11) return kGccProfileGcc14Cxx11Text;
        if (cxx14) return kGccProfileGcc14Cxx14Text;
        if (cxx17) return kGccProfileGcc14Cxx17Text;
        return kGccProfileGcc14Cxx20Text;
    }
    if (cxx11) return kGccProfileCxx11Text;
    if (cxx14) return kGccProfileCxx14Text;
    if (cxx17) return kGccProfileCxx17Text;
    return kGccProfileCxx20Text;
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
                          std::vector<std::filesystem::path> includeDirs) {
    GccProfile profile;
    profile.major = (major == 13 || major == 14) ? major : 15;
    profile.standard = standard.empty() ? "c++20" : std::string(standard);
    profile.version = std::move(version);
    profile.targetTriple = std::move(targetTriple);
    profile.predefinedMacrosText = profileTextFor(profile.major, profile.standard);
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
