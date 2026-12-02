#pragma once
#ifndef CRUCIBLECPP_TELEMETRY_H
#define CRUCIBLECPP_TELEMETRY_H

#include <windows.h>
#include <winhttp.h>
#include "Sha256.h"

#include <cstdint>
#include <iterator>
#include <random>
#include <string>
#include <thread>

namespace crucible {
namespace telemetry {

inline std::wstring anonymousId() {
    const wchar_t* keyPath = L"Software\\CrucibleCpp\\Telemetry";
    HKEY key = nullptr;
    wchar_t existing[128]{};
    DWORD size = sizeof(existing);
    DWORD type = 0;
    if (RegOpenKeyExW(HKEY_CURRENT_USER, keyPath, 0, KEY_QUERY_VALUE, &key) ==
        ERROR_SUCCESS) {
        const LONG result = RegQueryValueExW(
            key, L"Id", nullptr, &type, reinterpret_cast<BYTE*>(existing), &size);
        RegCloseKey(key);
        if (result == ERROR_SUCCESS && type == REG_SZ) {
            existing[(std::size(existing) - 1)] = L'\0';
            std::wstring value = existing;
            if (value.size() >= 16 && value.size() <= 64) return value;
        }
    }

    std::random_device device;
    std::mt19937_64 generator(static_cast<std::uint64_t>(device()) ^
                              static_cast<std::uint64_t>(GetTickCount64()) ^
                              static_cast<std::uint64_t>(GetCurrentProcessId()));
    static const wchar_t hex[] = L"0123456789abcdef";
    std::wstring value;
    value.reserve(32);
    for (int i = 0; i < 32; ++i) {
        value.push_back(hex[generator() & 0x0F]);
    }
    if (RegCreateKeyExW(HKEY_CURRENT_USER, keyPath, 0, nullptr, 0, KEY_WRITE,
                        nullptr, &key, nullptr) == ERROR_SUCCESS) {
        RegSetValueExW(key, L"Id", 0, REG_SZ,
                       reinterpret_cast<const BYTE*>(value.c_str()),
                       static_cast<DWORD>((value.size() + 1) * sizeof(wchar_t)));
        RegCloseKey(key);
    }
    return value;
}

inline std::string escapeJson(const std::string& value) {
    std::string result;
    result.reserve(value.size() + 8);
    for (char ch : value) {
        if (ch == '\\') result += "\\\\";
        else if (ch == '"') result += "\\\"";
        else if (ch == '\n') result += "\\n";
        else if (ch == '\r') result += "\\r";
        else result.push_back(ch);
    }
    return result;
}

inline std::wstring utf8ToWide(const std::string& value) {
    if (value.empty()) return {};
    const int length = MultiByteToWideChar(CP_UTF8, 0, value.data(),
                                           static_cast<int>(value.size()),
                                           nullptr, 0);
    if (length <= 0) return {};
    std::wstring result(static_cast<std::size_t>(length), L'\0');
    MultiByteToWideChar(CP_UTF8, 0, value.data(), static_cast<int>(value.size()),
                        result.data(), length);
    return result;
}

inline std::string wideToUtf8(const std::wstring& value) {
    if (value.empty()) return {};
    const int length = WideCharToMultiByte(CP_UTF8, 0, value.data(),
                                           static_cast<int>(value.size()),
                                           nullptr, 0, nullptr, nullptr);
    if (length <= 0) return {};
    std::string result(static_cast<std::size_t>(length), '\0');
    WideCharToMultiByte(CP_UTF8, 0, value.data(), static_cast<int>(value.size()),
                        result.data(), length, nullptr, nullptr);
    return result;
}

inline std::wstring deviceFingerprint() {
    HKEY key = nullptr;
    char guid[256]{};
    DWORD size = sizeof(guid);
    DWORD type = 0;
    if (RegOpenKeyExA(HKEY_LOCAL_MACHINE,
                      "SOFTWARE\\Microsoft\\Cryptography", 0,
                      KEY_QUERY_VALUE | KEY_WOW64_64KEY, &key) == ERROR_SUCCESS) {
        RegQueryValueExA(key, "MachineGuid", nullptr, &type,
                         reinterpret_cast<BYTE*>(guid), &size);
        RegCloseKey(key);
    }
    std::string source = guid;
    if (source.empty()) {
        char computer[256]{};
        DWORD length = sizeof(computer);
        GetComputerNameA(computer, &length);
        source = computer;
    }
    source += "|CrucibleCpp-Device";
    return utf8ToWide(crucible::sha256Hex(source));
}

inline void setAnonymousId(const std::wstring& value) {
    HKEY key = nullptr;
    if (RegCreateKeyExW(HKEY_CURRENT_USER, L"Software\\CrucibleCpp\\Telemetry",
                        0, nullptr, 0, KEY_WRITE, nullptr, &key, nullptr) ==
        ERROR_SUCCESS) {
        RegSetValueExW(key, L"Id", 0, REG_SZ,
                       reinterpret_cast<const BYTE*>(value.c_str()),
                       static_cast<DWORD>((value.size() + 1) * sizeof(wchar_t)));
        RegCloseKey(key);
    }
}

struct BanCheck {
    bool blocked = false;
    std::string reason;
    long long until = 0;
};

inline std::string postIdentity(const std::string& body) {
    HINTERNET session = WinHttpOpen(
        L"CrucibleCpp/3.1.4", WINHTTP_ACCESS_TYPE_DEFAULT_PROXY,
        WINHTTP_NO_PROXY_NAME, WINHTTP_NO_PROXY_BYPASS, 0);
    if (!session) return {};
    WinHttpSetTimeouts(session, 3000, 3000, 3000, 6000);
    HINTERNET connection = WinHttpConnect(session, L"hfsdr.cn",
                                          INTERNET_DEFAULT_HTTPS_PORT, 0);
    if (!connection) {
        WinHttpCloseHandle(session);
        return {};
    }
    HINTERNET request = WinHttpOpenRequest(
        connection, L"POST", L"/api/identity", nullptr, WINHTTP_NO_REFERER,
        WINHTTP_DEFAULT_ACCEPT_TYPES, WINHTTP_FLAG_SECURE);
    std::string response;
    if (request) {
        const std::wstring headers = L"Content-Type: application/json\r\n";
        if (WinHttpSendRequest(request, headers.c_str(), static_cast<DWORD>(-1L),
                               const_cast<char*>(body.data()),
                               static_cast<DWORD>(body.size()),
                               static_cast<DWORD>(body.size()), 0) &&
            WinHttpReceiveResponse(request, nullptr)) {
            char buffer[4096];
            DWORD read = 0;
            while (WinHttpReadData(request, buffer, sizeof(buffer), &read) && read > 0) {
                response.append(buffer, read);
                if (response.size() > 32768) break;
            }
        }
        WinHttpCloseHandle(request);
    }
    WinHttpCloseHandle(connection);
    WinHttpCloseHandle(session);
    return response;
}

inline BanCheck checkBan(const std::wstring& id) {
    BanCheck result;
    std::string ident;
    for (wchar_t ch : id) if (ch < 128) ident.push_back(static_cast<char>(ch));
    const std::string body = "{\"device\":\"" + wideToUtf8(deviceFingerprint()) +
                             "\",\"id\":\"" + ident + "\"}";
    const std::string response = postIdentity(body);
    if (response.find("\"scope\":\"all\"") == std::string::npos) return result;
    result.blocked = true;
    const std::string reasonMarker = "\"reason\":\"";
    const auto start = response.find(reasonMarker);
    if (start != std::string::npos) {
        std::size_t pos = start + reasonMarker.size();
        while (pos < response.size() && response[pos] != '"') {
            if (response[pos] == '\\' && pos + 1 < response.size()) {
                char next = response[pos + 1];
                if (next == 'n') result.reason.push_back('\n');
                else result.reason.push_back(next);
                pos += 2;
            } else {
                result.reason.push_back(response[pos++]);
            }
        }
    }
    const std::string untilMarker = "\"until\":";
    const auto untilStart = response.find(untilMarker);
    if (untilStart != std::string::npos) {
        std::size_t pos = untilStart + untilMarker.size();
        while (pos < response.size() && response[pos] >= '0' && response[pos] <= '9') {
            result.until = result.until * 10 + (response[pos] - '0');
            ++pos;
        }
    }
    return result;
}

inline bool post(const std::wstring& id, const char* event, const char* product) {
    if (id.empty()) return false;
    std::string idUtf8;
    idUtf8.reserve(id.size());
    for (wchar_t ch : id) {
        if (ch < 128) idUtf8.push_back(static_cast<char>(ch));
    }
    const std::string body =
        std::string("{\"id\":\"") + escapeJson(idUtf8) +
        "\",\"event\":\"" + event + "\",\"version\":\"3.1.4\",\"platform\":\"windows-x64\",\"product\":\"" +
        product + "\"}";

    HINTERNET session = WinHttpOpen(
        L"CrucibleCpp/3.1.4", WINHTTP_ACCESS_TYPE_DEFAULT_PROXY,
        WINHTTP_NO_PROXY_NAME, WINHTTP_NO_PROXY_BYPASS, 0);
    if (!session) return false;
    WinHttpSetTimeouts(session, 2000, 2000, 2000, 2000);
    HINTERNET connection = WinHttpConnect(session, L"hfsdr.cn",
                                          INTERNET_DEFAULT_HTTPS_PORT, 0);
    if (!connection) {
        WinHttpCloseHandle(session);
        return false;
    }
    HINTERNET request = WinHttpOpenRequest(
        connection, L"POST", L"/api/telemetry", nullptr, WINHTTP_NO_REFERER,
        WINHTTP_DEFAULT_ACCEPT_TYPES, WINHTTP_FLAG_SECURE);
    bool ok = false;
    if (request) {
        const std::wstring headers = L"Content-Type: application/json\r\n";
        ok = WinHttpSendRequest(
                 request, headers.c_str(), static_cast<DWORD>(-1L),
                 const_cast<char*>(body.data()), static_cast<DWORD>(body.size()),
                 static_cast<DWORD>(body.size()), 0) != FALSE &&
             WinHttpReceiveResponse(request, nullptr) != FALSE;
        DWORD status = 0;
        DWORD statusSize = sizeof(status);
        if (ok) {
            WinHttpQueryHeaders(request, WINHTTP_QUERY_STATUS_CODE |
                                             WINHTTP_QUERY_FLAG_NUMBER,
                                WINHTTP_HEADER_NAME_BY_INDEX, &status,
                                &statusSize, WINHTTP_NO_HEADER_INDEX);
            ok = status >= 200 && status < 300;
        }
        WinHttpCloseHandle(request);
    }
    WinHttpCloseHandle(connection);
    WinHttpCloseHandle(session);
    return ok;
}

inline void sendAsync(const std::wstring& id, const char* event,
                      const char* product) {
    if (id.empty()) return;
    std::thread([id, event = std::string(event), product = std::string(product)]() {
        post(id, event.c_str(), product.c_str());
    }).detach();
}

inline bool sendBlocking(const std::wstring& id, const char* event,
                         const char* product) {
    return post(id, event, product);
}

} // namespace telemetry
} // namespace crucible

#endif
