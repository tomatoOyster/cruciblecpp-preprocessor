#include <toml.hpp>

int main() {
    const auto data = toml::parse("answer = 42\n");
    return data["answer"].value_or(0) == 42 ? 0 : 1;
}
