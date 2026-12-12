#define CALL(f, ...) f(__VA_ARGS__)
#define PAIR(a, b) ((a) + (b))
#define GNU(fmt, ...) fmt , ## __VA_ARGS__
int a = PAIR(1, 2);
int b = CALL(PAIR, 3, 4);
const char* c = GNU("a", 1, 2);
const char* d = GNU("b");
