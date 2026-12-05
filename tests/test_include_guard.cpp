// A conventional include guard must let repeated includes skip the whole file.
#include "guarded.h"
#include "guarded.h"
#include "guarded.h"

static_assert(GUARDED_VALUE == 42, "include guard value");

int main() {
    return 0;
}
