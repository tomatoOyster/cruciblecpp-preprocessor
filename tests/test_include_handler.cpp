#include "IncludeHandler.h"

#include <cassert>
#include <filesystem>
#include <fstream>
#include <string>

namespace {

void writeFile(const std::filesystem::path& path) {
    std::ofstream stream(path, std::ios::binary);
    stream << "// fixture\n";
}

} // namespace

int main() {
    namespace fs = std::filesystem;
    const fs::path root =
        fs::temp_directory_path() / "crucible-include-handler-test";
    std::error_code ec;
    fs::remove_all(root, ec);
    fs::create_directories(root / "user" / "nested");
    fs::create_directories(root / "system");
    writeFile(root / "user" / "nested" / "local.h");
    writeFile(root / "system" / "system.h");

    crucible::IncludeHandler handler({root / "user"}, {root / "system"});
    const fs::path source = root / "main.cpp";
    writeFile(source);

    const auto first = handler.resolve("nested/local.h", true, source);
    assert(first.has_value());
    const auto second = handler.resolve("nested/local.h", true, source);
    assert(second.has_value());
    assert(*first == *second);

    assert(handler.resolve("missing.h", true, source) == std::nullopt);
    assert(handler.resolve("missing.h", true, source) == std::nullopt);

    assert(handler.isSystemPath(root / "system" / "system.h"));
    assert(!handler.isSystemPath(root / "user" / "nested" / "local.h"));

    assert(handler.markOnce(root / "system" / "system.h"));
    assert(!handler.markOnce(root / "system" / "system.h"));
    assert(handler.isOnce(root / "system" / "system.h"));

    fs::remove_all(root, ec);
    return 0;
}
