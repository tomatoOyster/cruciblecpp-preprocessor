#define S(x) #x
#define XS(x) S(x)
#define CAT(a, b) a##b
#define XCAT(a, b) CAT(a, b)
#define EMPTY
const char* a = S(  a   +   b  );
const char* b = XS(EMPTY);
const char* c = S("x");
int CAT(1, 2) = 3;
int XCAT(4, 5) = 6;
int CAT(EMPTY, 7) = 8;
