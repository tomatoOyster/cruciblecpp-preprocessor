#define f(x) x
#define g f
#define SELF SELF
int a = f(f(1));
int b = g(2);
SELF
