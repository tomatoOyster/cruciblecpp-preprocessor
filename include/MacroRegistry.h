#pragma once

#include "Token.h"

#include <optional>
#include <string>
#include <string_view>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace crucible {

class DiagnosticSink;

struct TransparentStringHash {
    using is_transparent = void;

    std::size_t operator()(std::string_view value) const noexcept {
        return std::hash<std::string_view>{}(value);
    }
    std::size_t operator()(const std::string& value) const noexcept {
        return std::hash<std::string_view>{}(value);
    }
};

struct MacroDefinition {
    std::string name;
    bool functionLike = false;
    std::vector<std::string> params;
    bool variadic = false;
    std::string variadicName = "__VA_ARGS__";
    std::vector<Token> replacement;
    SourceLocation definitionLoc;
    bool isBuiltin = false;
};

class MacroRegistry {
public:
    bool define(const MacroDefinition& definition, DiagnosticSink& diagnostics);
    bool undef(std::string_view name);
    const MacroDefinition* find(std::string_view name) const;
    bool contains(std::string_view name) const;
    void markUsed(std::string_view name) {
        if (used_.find(name) == used_.end()) {
            used_.emplace(name);
        }
    }
    bool isUsed(std::string_view name) const {
        return used_.find(name) != used_.end();
    }

    void pushMacro(std::string_view name);
    void popMacro(std::string_view name, DiagnosticSink& diagnostics);

    const std::unordered_map<std::string, MacroDefinition, TransparentStringHash,
                             std::equal_to<>>&
    all() const {
        return macros_;
    }

    static bool definitionsEquivalent(const MacroDefinition& a,
                                      const MacroDefinition& b);

private:
    std::unordered_map<std::string, MacroDefinition, TransparentStringHash,
                       std::equal_to<>>
        macros_;
    std::unordered_set<std::string, TransparentStringHash, std::equal_to<>>
        used_;
    std::unordered_map<std::string,
                       std::vector<std::optional<MacroDefinition>>,
                       TransparentStringHash, std::equal_to<>>
        pushed_;
};

} // namespace crucible
