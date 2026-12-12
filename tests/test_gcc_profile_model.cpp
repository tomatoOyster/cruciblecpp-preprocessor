#include "GccProfile.h"
#include <cassert>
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
    const auto p = crucible::makeGccProfile(
        15, "c++20", "15.2.0", "x86_64-w64-mingw32");
    assert(p.targetTriple == "x86_64-w64-mingw32");
    assert(p.builtinAvailable("__builtin_expect"));
    assert(crucible::gccPlatformFromTarget("x86_64-linux-gnu") == "linux-x64");
    assert(crucible::gccPlatformFromTarget("aarch64-unknown-linux-gnu") == "linux-arm64");
    assert(crucible::gccPlatformFromTarget("x86_64-apple-darwin") == "macos-x64");
    assert(crucible::gccAbiFromTarget("x86_64-linux-gnu") == "sysv");
    return 0;
}
