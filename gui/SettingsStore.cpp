#include "SettingsStore.h"

#include <algorithm>
#include <cstdlib>
#include <fstream>
#include <iterator>
#include <sstream>
#include <system_error>
#include <vector>

namespace crucible::gui {
namespace {

constexpr wchar_t kSettingsFileName[] = L"settings.ini";
constexpr wchar_t kLegacyLaunchCountFileName[] = L"launch-count.ini";
constexpr wchar_t kResetRegistryKey[] = L"Software\\CrucibleCppResetState";
constexpr wchar_t kResetValue[] = L"Pending";
constexpr wchar_t kLegacyResetKey[] = L"Software\\CrucibleCppReset";
constexpr wchar_t kRegistryGeneration[] = L"__generation";
constexpr wchar_t kFileSchema[] = L"schema";
constexpr wchar_t kFileGeneration[] = L"generation";
constexpr int kSchemaVersion = 3;

std::string toUtf8(const std::wstring& text) {
    if (text.empty()) return {};
    const int needed = WideCharToMultiByte(CP_UTF8, 0, text.data(),
                                           static_cast<int>(text.size()),
                                           nullptr, 0, nullptr, nullptr);
    if (needed <= 0) return {};
    std::string result(static_cast<std::size_t>(needed), '\0');
    WideCharToMultiByte(CP_UTF8, 0, text.data(), static_cast<int>(text.size()),
                        result.data(), needed, nullptr, nullptr);
    return result;
}

std::wstring fromUtf8(const std::string& bytes) {
    if (bytes.empty()) return {};
    const int needed = MultiByteToWideChar(CP_UTF8, 0, bytes.data(),
                                           static_cast<int>(bytes.size()),
                                           nullptr, 0);
    if (needed <= 0) return {};
    std::wstring result(static_cast<std::size_t>(needed), L'\0');
    MultiByteToWideChar(CP_UTF8, 0, bytes.data(), static_cast<int>(bytes.size()),
                        result.data(), needed);
    return result;
}

bool pathExists(const std::filesystem::path& path) {
    std::error_code error;
    return std::filesystem::exists(path, error);
}

// "C:\...\settings.ini：拒绝访问。（5）" — the path plus the Windows message
// makes permission problems obvious instead of a generic failure.
std::wstring describeError(const std::wstring& subject, DWORD error) {
    wchar_t* buffer = nullptr;
    const DWORD length = FormatMessageW(
        FORMAT_MESSAGE_ALLOCATE_BUFFER | FORMAT_MESSAGE_FROM_SYSTEM |
            FORMAT_MESSAGE_IGNORE_INSERTS,
        nullptr, error, 0, reinterpret_cast<wchar_t*>(&buffer), 0, nullptr);
    std::wstring text;
    if (length > 0 && buffer) text.assign(buffer, length);
    if (buffer) LocalFree(buffer);
    while (!text.empty() && (text.back() == L'\r' || text.back() == L'\n' ||
                             text.back() == L' ' || text.back() == L'\t')) {
        text.pop_back();
    }
    if (text.empty()) {
        text = L"错误 " + std::to_wstring(error);
    } else {
        text += L"（" + std::to_wstring(error) + L"）";
    }
    return subject + L"：" + text;
}

std::wstring registrySubject(const std::wstring& path) {
    return L"HKEY_CURRENT_USER\\" + path;
}

// RegCreateKeyExW does not create missing intermediate keys, so the whole
// Software\Vendor\Product path is created one component at a time.
bool createRegistryPath(const std::wstring& path, REGSAM access, HKEY* result,
                        DWORD* error) {
    *result = nullptr;
    *error = 0;
    HKEY parent = nullptr;
    std::size_t start = 0;
    while (start <= path.size()) {
        const std::size_t separator = path.find(L'\\', start);
        const std::wstring component =
            path.substr(start, separator == std::wstring::npos
                                   ? std::wstring::npos
                                   : separator - start);
        if (!component.empty()) {
            HKEY child = nullptr;
            const LONG status = RegCreateKeyExW(
                parent ? parent : HKEY_CURRENT_USER, component.c_str(), 0, nullptr,
                0, access | KEY_WRITE, nullptr, &child, nullptr);
            if (parent) RegCloseKey(parent);
            parent = nullptr;
            if (status != ERROR_SUCCESS) {
                *error = static_cast<DWORD>(status);
                return false;
            }
            parent = child;
        }
        if (separator == std::wstring::npos) break;
        start = separator + 1;
    }
    if (!parent) {
        *error = ERROR_INVALID_PARAMETER;
        return false;
    }
    *result = parent;
    return true;
}

std::filesystem::path defaultDirectory() {
    wchar_t buffer[MAX_PATH * 2]{};
    const DWORD length = GetEnvironmentVariableW(L"APPDATA", buffer,
                                                 static_cast<DWORD>(std::size(buffer)));
    const std::filesystem::path base = length > 0 ? std::filesystem::path(buffer)
                                                  : std::filesystem::path(L".");
    return base / L"CrucibleCpp";
}

} // namespace

SettingsStore::SettingsStore()
    : SettingsStore(defaultDirectory(), L"Software\\CrucibleCpp\\Settings") {}

SettingsStore::SettingsStore(std::filesystem::path directory, std::wstring registryKey)
    : directory_(std::move(directory)), registryKey_(std::move(registryKey)) {}

std::filesystem::path SettingsStore::path() const {
    return directory_ / kSettingsFileName;
}

bool SettingsStore::pendingReset() const {
    HKEY key = nullptr;
    if (RegOpenKeyExW(HKEY_CURRENT_USER, kResetRegistryKey, 0,
                      KEY_QUERY_VALUE, &key) != ERROR_SUCCESS) {
        return false;
    }
    DWORD value = 0;
    DWORD size = sizeof(value);
    DWORD type = 0;
    const LONG result = RegQueryValueExW(
        key, kResetValue, nullptr, &type,
        reinterpret_cast<BYTE*>(&value), &size);
    RegCloseKey(key);
    return result == ERROR_SUCCESS && type == REG_DWORD && value != 0;
}

void SettingsStore::begin() const {
    if (loaded_) return;
    loaded_ = true;

    if (pendingReset()) {
        // A previous instance asked for a reset but could not finish it, or
        // this instance just wrote the marker. Never load anything in that
        // state: the old data is about to disappear.
        resetRequested_ = true;
        finishPendingReset();
        resetRequested_ = pendingReset();
        return;
    }

    Snapshot fromFile;
    Snapshot fromRegistry;
    loadFile(fromFile);
    loadRegistry(fromRegistry);

    const Snapshot* chosen = nullptr;
    if (fromFile.valid &&
        (!fromRegistry.valid || fromFile.generation >= fromRegistry.generation)) {
        chosen = &fromFile;
    } else if (fromRegistry.valid) {
        chosen = &fromRegistry;
    }
    if (!chosen) return;

    values_ = chosen->values;
    generation_ = chosen->generation;

    // Keys written by older builds that this build never restores. Dropping
    // them here also removes them from disk on the next save.
    values_.erase(L"input");
    values_.erase(L"output");
    const auto dismissed = values_.find(L"announcementDismissed");
    if (dismissed != values_.end()) {
        if (values_.find(L"announcementLastSeen") == values_.end()) {
            values_[L"announcementLastSeen"] = dismissed->second;
        }
        values_.erase(dismissed);
    }
}

std::wstring SettingsStore::get(const wchar_t* key, const wchar_t* fallback) const {
    if (!loaded_) begin();
    const auto found = values_.find(key ? key : L"");
    if (found != values_.end()) return found->second;
    return fallback ? fallback : L"";
}

bool SettingsStore::flag(const wchar_t* key, bool fallback) const {
    const std::wstring value = get(key);
    if (value.empty()) return fallback;
    return value != L"0" && value != L"false";
}

int SettingsStore::number(const wchar_t* key, int fallback) const {
    const std::wstring value = get(key);
    if (value.empty()) return fallback;
    wchar_t* end = nullptr;
    const long parsed = std::wcstol(value.c_str(), &end, 10);
    if (end == value.c_str()) return fallback;
    return static_cast<int>(parsed);
}

void SettingsStore::set(const wchar_t* key, const std::wstring& value) {
    if (!loaded_) begin();
    if (!key || !*key) return;
    values_[key] = value;
}

bool SettingsStore::save() {
    if (!loaded_) begin();
    if (resetRequested_ || pendingReset()) {
        // The user asked for a reset; do not resurrect the old state.
        resetRequested_ = true;
        lastError_ = L"缓存正在重置，写入已暂停。";
        return false;
    }

    lastError_.clear();
    std::error_code error;
    std::filesystem::create_directories(directory_, error);

    const unsigned long long next = generation_ + 1;
    const bool fileWritten = writeFile(next);
    const std::wstring fileError = lastError_;
    lastError_.clear();
    const bool registryWritten = writeRegistry(next);
    if (fileWritten || registryWritten) {
        generation_ = next;
        lastError_.clear();
        return true;
    }
    if (!fileError.empty() && !lastError_.empty()) {
        lastError_ = fileError + L"\n" + lastError_;
    } else if (!fileError.empty()) {
        lastError_ = fileError;
    }
    return false;
}

bool SettingsStore::reset() {
    loaded_ = true;
    values_.clear();
    generation_ = 0;
    lastError_.clear();

    std::error_code error;
    std::filesystem::create_directories(directory_, error);
    if (!createMarker()) {
        resetRequested_ = false;
        return false;
    }
    resetRequested_ = true;

    const bool registryClean = deleteRegistryStore();
    const bool filesClean = deleteDataFiles();
    bool clean = registryClean && filesClean;
    if (clean) {
        clean = removeMarker();
        if (clean) {
            std::error_code removeError;
            std::filesystem::remove(directory_, removeError);
        }
    }
    // resetRequested_ stays true on purpose: this instance must never write
    // the settings back while it finishes shutting down.
    return clean;
}

void SettingsStore::loadFile(Snapshot& snapshot) const {
    std::ifstream file(path(), std::ios::binary);
    if (!file) return;
    std::string bytes((std::istreambuf_iterator<char>(file)),
                      std::istreambuf_iterator<char>());
    if (bytes.size() >= 3 &&
        static_cast<unsigned char>(bytes[0]) == 0xEF &&
        static_cast<unsigned char>(bytes[1]) == 0xBB &&
        static_cast<unsigned char>(bytes[2]) == 0xBF) {
        bytes.erase(0, 3);
    }

    std::wstringstream stream(fromUtf8(bytes));
    std::map<std::wstring, std::wstring> parsed;
    unsigned long long generation = 0;
    int schema = 1;
    bool sawEntry = false;
    std::wstring line;
    while (std::getline(stream, line)) {
        if (!line.empty() && line.back() == L'\r') line.pop_back();
        if (line.empty() || line.front() == L'[' || line.front() == L'#' ||
            line.front() == L';') {
            continue;
        }
        const std::size_t equals = line.find(L'=');
        if (equals == std::wstring::npos || equals == 0) continue;
        const std::wstring key = line.substr(0, equals);
        const std::wstring value = unescape(line.substr(equals + 1));
        if (key == kFileSchema) {
            schema = std::wcstol(value.c_str(), nullptr, 10);
            sawEntry = true;
        } else if (key == kFileGeneration) {
            generation = std::wcstoull(value.c_str(), nullptr, 10);
            sawEntry = true;
        } else {
            parsed[key] = value;
            sawEntry = true;
        }
    }

    // No readable entry, or the file belongs to a newer schema that this build
    // must not guess at; let the registry mirror win in both cases.
    if (!sawEntry || schema > kSchemaVersion) return;

    snapshot.valid = true;
    snapshot.generation = generation;
    snapshot.values = std::move(parsed);
}

void SettingsStore::loadRegistry(Snapshot& snapshot) const {
    HKEY key = nullptr;
    if (RegOpenKeyExW(HKEY_CURRENT_USER, registryKey_.c_str(), 0, KEY_QUERY_VALUE,
                      &key) != ERROR_SUCCESS) {
        return;
    }

    std::map<std::wstring, std::wstring> raw;
    wchar_t nameBuffer[512]{};
    std::vector<wchar_t> data(32768);
    DWORD index = 0;
    for (;;) {
        DWORD nameLength = static_cast<DWORD>(std::size(nameBuffer));
        DWORD dataLength = static_cast<DWORD>(data.size() * sizeof(wchar_t));
        DWORD type = 0;
        const LONG result = RegEnumValueW(
            key, index++, nameBuffer, &nameLength, nullptr, &type,
            reinterpret_cast<BYTE*>(data.data()), &dataLength);
        if (result != ERROR_SUCCESS) break;
        if (type != REG_SZ && type != REG_EXPAND_SZ) continue;
        data.back() = L'\0';
        raw[nameBuffer] = data.data();
    }
    RegCloseKey(key);

    // Values written before the generation counter exist keep their raw text;
    // values written by this build are escaped the same way as the file.
    bool modern = false;
    unsigned long long generation = 0;
    const auto generationValue = raw.find(kRegistryGeneration);
    if (generationValue != raw.end()) {
        modern = true;
        generation = std::wcstoull(generationValue->second.c_str(), nullptr, 10);
        raw.erase(generationValue);
    }

    snapshot.valid = true;
    snapshot.generation = generation;
    for (const auto& [name, value] : raw) {
        snapshot.values[name] = modern ? unescape(value) : value;
    }
}

bool SettingsStore::writeFile(unsigned long long generation) const {
    std::error_code error;
    std::filesystem::create_directories(directory_, error);
    if (!pathExists(directory_)) {
        lastError_ = describeError(directory_.wstring(),
                                   error ? static_cast<DWORD>(error.value())
                                         : ERROR_PATH_NOT_FOUND);
        return false;
    }

    const std::string bytes = toUtf8(serialize(generation));
    const std::filesystem::path target = path();
    const std::filesystem::path temporary =
        directory_ / (L"settings." + std::to_wstring(GetCurrentProcessId()) + L".tmp");

    HANDLE handle = CreateFileW(temporary.c_str(), GENERIC_WRITE, 0, nullptr,
                                CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (handle == INVALID_HANDLE_VALUE) {
        lastError_ = describeError(target.wstring(), GetLastError());
        return false;
    }
    DWORD written = 0;
    const BOOL wrote = WriteFile(handle, bytes.data(),
                                 static_cast<DWORD>(bytes.size()), &written, nullptr);
    const DWORD writeError = GetLastError();
    const BOOL flushed = FlushFileBuffers(handle);
    const DWORD flushError = GetLastError();
    CloseHandle(handle);
    if (!wrote || written != bytes.size() || !flushed) {
        lastError_ = describeError(
            target.wstring(),
            !wrote ? writeError
                   : (written != bytes.size() ? ERROR_WRITE_FAULT : flushError));
        DeleteFileW(temporary.c_str());
        return false;
    }

    // The target can be briefly locked by an indexer or antivirus. Retrying
    // is cheap and keeps the previous generation intact on failure.
    for (int attempt = 0; attempt < 4; ++attempt) {
        if (MoveFileExW(temporary.c_str(), target.c_str(),
                        MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)) {
            return true;
        }
        Sleep(20 * (attempt + 1));
    }
    lastError_ = describeError(target.wstring(), GetLastError());
    DeleteFileW(temporary.c_str());
    return false;
}

bool SettingsStore::writeRegistry(unsigned long long generation) const {
    HKEY key = nullptr;
    DWORD createError = 0;
    if (!createRegistryPath(registryKey_, KEY_QUERY_VALUE | KEY_SET_VALUE, &key,
                            &createError)) {
        lastError_ = describeError(registrySubject(registryKey_), createError);
        return false;
    }

    bool ok = true;
    // Drop every old value first so keys removed from the model do not linger.
    for (;;) {
        wchar_t nameBuffer[512]{};
        DWORD nameLength = static_cast<DWORD>(std::size(nameBuffer));
        const LONG result = RegEnumValueW(key, 0, nameBuffer, &nameLength, nullptr,
                                          nullptr, nullptr, nullptr);
        if (result != ERROR_SUCCESS) break;
        const LONG deleteResult = RegDeleteValueW(key, nameBuffer);
        if (deleteResult != ERROR_SUCCESS) {
            lastError_ = describeError(
                registrySubject(registryKey_) + L"\\" + nameBuffer, deleteResult);
            ok = false;
            break;
        }
    }

    for (const auto& [name, value] : values_) {
        const std::wstring escaped = escape(value);
        const LONG result = RegSetValueExW(
            key, name.c_str(), 0, REG_SZ,
            reinterpret_cast<const BYTE*>(escaped.c_str()),
            static_cast<DWORD>((escaped.size() + 1) * sizeof(wchar_t)));
        if (result != ERROR_SUCCESS) {
            lastError_ = describeError(
                registrySubject(registryKey_) + L"\\" + name,
                static_cast<DWORD>(result));
            ok = false;
        }
    }

    // The generation goes last: an interrupted write leaves the mirror without
    // a counter, which makes the file the winner instead of mixing both.
    const std::wstring generationText = std::to_wstring(generation);
    const LONG result = RegSetValueExW(
        key, kRegistryGeneration, 0, REG_SZ,
        reinterpret_cast<const BYTE*>(generationText.c_str()),
        static_cast<DWORD>((generationText.size() + 1) * sizeof(wchar_t)));
    if (result != ERROR_SUCCESS) {
        lastError_ = describeError(
            registrySubject(registryKey_) + L"\\" + kRegistryGeneration,
            static_cast<DWORD>(result));
        ok = false;
    }

    RegCloseKey(key);
    return ok;
}

bool SettingsStore::createMarker() const {
    HKEY key = nullptr;
    const LONG created = RegCreateKeyExW(
        HKEY_CURRENT_USER, kResetRegistryKey, 0, nullptr, 0, KEY_WRITE,
        nullptr, &key, nullptr);
    if (created != ERROR_SUCCESS) {
        lastError_ = describeError(registrySubject(kResetRegistryKey), created);
        return false;
    }
    const DWORD enabled = 1;
    const LONG result = RegSetValueExW(
        key, kResetValue, 0, REG_DWORD,
        reinterpret_cast<const BYTE*>(&enabled), sizeof(enabled));
    RegCloseKey(key);
    if (result != ERROR_SUCCESS) {
        lastError_ = describeError(registrySubject(kResetRegistryKey) +
                                       L"\\" + kResetValue,
                                   result);
        return false;
    }
    return true;
}

bool SettingsStore::removeMarker() const {
    HKEY key = nullptr;
    if (RegOpenKeyExW(HKEY_CURRENT_USER, kResetRegistryKey, 0,
                      KEY_SET_VALUE, &key) != ERROR_SUCCESS) {
        return true; // already absent
    }
    const LONG removed = RegDeleteValueW(key, kResetValue);
    RegCloseKey(key);
    if (removed != ERROR_SUCCESS && removed != ERROR_FILE_NOT_FOUND) {
        lastError_ = describeError(registrySubject(kResetRegistryKey), removed);
        return false;
    }
    RegDeleteKeyW(HKEY_CURRENT_USER, kResetRegistryKey);
    return true;
}

bool SettingsStore::deleteDataFiles() const {
    bool clean = true;
    const wchar_t* known[] = {kSettingsFileName, kLegacyLaunchCountFileName,
                              L"reset.pending"};
    for (const wchar_t* name : known) {
        const std::filesystem::path target = directory_ / name;
        if (!pathExists(target)) continue;
        bool removed = false;
        DWORD failure = 0;
        for (int attempt = 0; attempt < 4 && !removed; ++attempt) {
            removed = DeleteFileW(target.c_str()) != 0;
            if (!removed) {
                failure = GetLastError();
                Sleep(25 * (attempt + 1));
            }
        }
        if (!removed && pathExists(target)) {
            lastError_ = describeError(target.wstring(),
                                       failure ? failure : ERROR_ACCESS_DENIED);
            clean = false;
        }
    }

    std::vector<std::filesystem::path> temporaryFiles;
    std::error_code error;
    for (std::filesystem::directory_iterator it(directory_, error), end;
         !error && it != end; it.increment(error)) {
        const std::wstring name = it->path().filename().wstring();
        if (name.size() < 12 || name.compare(0, 9, L"settings.") != 0) continue;
        if (name.compare(name.size() - 4, 4, L".tmp") != 0) continue;
        temporaryFiles.push_back(it->path());
    }
    for (const auto& temporary : temporaryFiles) {
        std::error_code removeError;
        std::filesystem::remove(temporary, removeError);
    }
    return clean;
}

void SettingsStore::finishPendingReset() const {
    const bool registryClean = deleteRegistryStore();
    if (registryClean && deleteDataFiles()) {
        removeMarker();
        std::error_code error;
        std::filesystem::remove(directory_, error);
    }
}

bool SettingsStore::deleteRegistryStore() const {
    // Drop the vendor key as well, but only when it is nested below Software;
    // a one-level key such as Software\Settings must never take Software down.
    const std::size_t separator = registryKey_.rfind(L'\\');
    if (separator != std::wstring::npos && separator > 0) {
        const std::wstring parent = registryKey_.substr(0, separator);
        if (parent.find(L'\\') != std::wstring::npos) {
            RegDeleteTreeW(HKEY_CURRENT_USER, parent.c_str());
        }
    }
    const LONG status = RegDeleteTreeW(HKEY_CURRENT_USER, registryKey_.c_str());
    // Marker key used by builds before the reset marker moved into the cache
    // directory; drop it so an old marker cannot confuse a later version.
    RegDeleteTreeW(HKEY_CURRENT_USER, kLegacyResetKey);

    // RegDeleteTreeW reports success even for a missing key, so verify it.
    HKEY key = nullptr;
    if (RegOpenKeyExW(HKEY_CURRENT_USER, registryKey_.c_str(), 0, KEY_READ,
                      &key) == ERROR_SUCCESS) {
        RegCloseKey(key);
        lastError_ = describeError(
            registrySubject(registryKey_),
            status != ERROR_SUCCESS ? static_cast<DWORD>(status)
                                    : ERROR_ACCESS_DENIED);
        return false;
    }
    return true;
}

std::wstring SettingsStore::serialize(unsigned long long generation) const {
    std::wstring text = L"[gui]\n";
    text += std::wstring(kFileSchema) + L"=" + std::to_wstring(kSchemaVersion) + L"\n";
    text += std::wstring(kFileGeneration) + L"=" + std::to_wstring(generation) + L"\n";
    for (const auto& [key, value] : values_) {
        text += key;
        text += L"=";
        text += escape(value);
        text += L"\n";
    }
    return text;
}

std::wstring SettingsStore::escape(const std::wstring& text) {
    std::wstring result;
    result.reserve(text.size());
    for (const wchar_t ch : text) {
        if (ch == L'\\') {
            result += L"\\\\";
        } else if (ch == L'\n') {
            result += L"\\n";
        } else if (ch == L'\r') {
            result += L"\\r";
        } else {
            result.push_back(ch);
        }
    }
    return result;
}

std::wstring SettingsStore::unescape(const std::wstring& text) {
    std::wstring result;
    result.reserve(text.size());
    for (std::size_t i = 0; i < text.size(); ++i) {
        if (text[i] != L'\\' || i + 1 >= text.size()) {
            result.push_back(text[i]);
            continue;
        }
        const wchar_t next = text[++i];
        if (next == L'n') {
            result.push_back(L'\n');
        } else if (next == L'r') {
            result.push_back(L'\r');
        } else if (next == L'\\') {
            result.push_back(L'\\');
        } else {
            result.push_back(L'\\');
            result.push_back(next);
        }
    }
    return result;
}

} // namespace crucible::gui
