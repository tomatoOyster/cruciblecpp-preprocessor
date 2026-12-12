#define F(a, ...) (a __VA_OPT__(+ (__VA_ARGS__)))
#define G(...) (0 __VA_OPT__(+ __VA_ARGS__))
int a = F(1);
int b = F(2, 3);
int c = G();
int d = G(4, 5);
