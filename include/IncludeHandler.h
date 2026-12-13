#pragma once

#include <filesystem>
#include <optional>
#include <string>
#include <string_view>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace crucible {

class IncludeHandler {
public:
    IncludeHandler(std::vector<std::filesystem::path> userDirs,
                   std::vector<std::filesystem::path> systemDirs);

    std::optional<std::filesystem::path> resolve(
        std::string_view name, bool angled,
        const std::filesystem::path& currentFile,
        bool includeNext = false) const;

    bool exists(std::string_view name, bool angled,
                const std::filesystem::path& currentFile,
                bool includeNext = false) const;
    bool isSystemPath(const std::filesystem::path& path) const;

    // Locate an adjacent GCC precompiled header (<header>.gch) without
    // requiring the header source to exist. Used only for diagnostics/policy.
    std::optional<std::filesystem::path> findPrecompiledHeader(
        std::string_view name, bool angled,
        const std::filesystem::path& currentFile,
        bool includeNext = false) const;

    std::string canonicalKey(const std::filesystem::path& path) const;

    bool markOnce(const std::filesystem::path& path);
    bool isOnce(const std::filesystem::path& path) const;

    const std::vector<std::filesystem::path>& userDirs() const {
        return userDirs_;
    }
    const std::vector<std::filesystem::path>& systemDirs() const {
        return systemDirs_;
    }

private:
    std::vector<std::filesystem::path> userDirs_;
    std::vector<std::filesystem::path> systemDirs_;
    std::vector<std::filesystem::path> searchDirs_;
    std::vector<std::string> searchDirKeys_;
    std::vector<std::string> systemDirKeys_;
    mutable std::unordered_map<std::string, std::string> canonicalCache_;
    mutable std::unordered_map<std::string, std::filesystem::path> resolveCache_;
    std::unordered_set<std::string> onceFiles_;
};

} // namespace crucible
