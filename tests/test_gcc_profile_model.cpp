#include "GccProfile.h"
#include <cassert>
#include <string>
int main() {
    for (int major : {13, 14, 15}) {
        const auto profile = crucible::makeGccProfile(
            major, "c++20", "15.2.0", "x86_64-w64-mingw32");
        assert(profile.major == major);
        assert(!profile.predefinedMacrosText.empty());
        assert(profile.platform == "windows-x64");
        assert(profile.abi == "mingw64");
        assert(profile.standardLibrary == "libstdc++");
    }
    for (std::string standard : {"c++11", "c++14", "c++17", "c++20",
                                  "c++23", "c++26"}) {
        const auto profile = crucible::makeGccProfile(
            15, standard, "15.2.0", "x86_64-w64-mingw32");
        assert(profile.standard == standard);
        assert(!profile.predefinedMacrosText.empty());
    }
    assert(crucible::makeGccProfile(15, "c++2b", "", "").standard == "c++23");
    assert(crucible::makeGccProfile(15, "c++2c", "", "").standard == "c++26");

    const auto runtime = crucible::makeGccProfile(
        15, "c++20", "15.2.0", "x86_64-w64-mingw32", {},
        "#define __GNUC__ 15\n#define __GNUC_MINOR__ 2\n",
        "#define __GLIBCXX__ 20250808\n#define _GLIBCXX_USE_CXX11_ABI 1\n"
        "#define _GLIBCXX_CXX_CONFIG_H 1\n");
    assert(runtime.predefinedMacrosText.find("__GLIBCXX__") != std::string::npos);
    assert(runtime.predefinedMacrosText.find("_GLIBCXX_USE_CXX11_ABI") != std::string::npos);
    assert(runtime.predefinedMacrosText.find("_GLIBCXX_CXX_CONFIG_H") == std::string::npos);
    assert(runtime.builtinAvailable("__builtin_expect"));
    assert(crucible::gccPlatformFromTarget("x86_64-linux-gnu") == "linux-x64");
    assert(crucible::gccPlatformFromTarget("aarch64-unknown-linux-gnu") == "linux-arm64");
    assert(crucible::gccPlatformFromTarget("x86_64-apple-darwin") == "macos-x64");
    assert(crucible::gccAbiFromTarget("x86_64-linux-gnu") == "sysv");
    return 0;
}
