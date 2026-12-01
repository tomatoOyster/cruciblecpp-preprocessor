#pragma once

#include <windows.h>

#include <filesystem>
#include <map>
#include <string>

namespace crucible::gui {

// Owns everything the GUI keeps between runs: options, agreement state, the
// launch counter and the announcement read marker.
//
// Persistence is deliberately simple and redundant:
//   * %APPDATA%\CrucibleCpp\settings.ini is human readable and replaced
//     atomically (per-process temp file + MoveFileEx).
//   * HKCU\Software\CrucibleCpp\Settings holds a mirror, so a locked or
//     missing file cannot silently discard the user's settings.
//   * Both stores carry an increasing generation counter; the newest store
//     wins. A failed write on either side therefore never resurrects stale
//     values.
//
// Resetting is crash safe: reset.pending is created before anything is
// removed. begin() notices the marker and finishes the cleanup on the next
// launch, and save() refuses to write while the marker exists.
class SettingsStore {
public:
    SettingsStore();
    SettingsStore(std::filesystem::path directory, std::wstring registryKey);
    SettingsStore(const SettingsStore&) = delete;
    SettingsStore& operator=(const SettingsStore&) = delete;

    // Loads the newest snapshot once. Also completes an interrupted reset.
    // Called lazily by the accessors, so every entry point is safe.
    void begin() const;

    std::wstring get(const wchar_t* key, const wchar_t* fallback = L"") const;
    bool flag(const wchar_t* key, bool fallback) const;
    int number(const wchar_t* key, int fallback) const;
    void set(const wchar_t* key, const std::wstring& value);

    // Writes the file and the registry mirror. Returns true when at least one
    // of them accepted the snapshot.
    bool save();

    // Removes settings.ini, the registry mirror and any leftover temporary or
    // legacy files. Returns true when every store is clean.
    bool reset();

    bool pendingReset() const;

    // Human readable description of the last failed operation (path or
    // registry key plus the Windows error). Empty after a successful save.
    const std::wstring& lastError() const { return lastError_; }

    const std::filesystem::path& directory() const { return directory_; }
    unsigned long long generation() const {
        if (!loaded_) begin();
        return generation_;
    }

private:
    struct Snapshot {
        bool valid = false;
        unsigned long long generation = 0;
        std::map<std::wstring, std::wstring> values;
    };

    std::filesystem::path path() const;
    std::filesystem::path markerPath() const;

    void loadFile(Snapshot& snapshot) const;
    void loadRegistry(Snapshot& snapshot) const;
    bool writeFile(unsigned long long generation) const;
    bool writeRegistry(unsigned long long generation) const;
    bool createMarker() const;
    bool removeMarker() const;
    bool deleteDataFiles() const;
    void finishPendingReset() const;
    bool deleteRegistryStore() const;

    std::wstring serialize(unsigned long long generation) const;
    static std::wstring escape(const std::wstring& text);
    static std::wstring unescape(const std::wstring& text);

    std::filesystem::path directory_;
    std::wstring registryKey_;
    mutable std::map<std::wstring, std::wstring> values_;
    mutable unsigned long long generation_ = 0;
    mutable bool loaded_ = false;
    mutable bool resetRequested_ = false;
    mutable std::wstring lastError_;
};

} // namespace crucible::gui
