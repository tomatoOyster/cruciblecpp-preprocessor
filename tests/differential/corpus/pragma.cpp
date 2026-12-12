#define DO_PRAGMA(x) _Pragma(#x)
DO_PRAGMA(GCC diagnostic push)
DO_PRAGMA(GCC diagnostic ignored "-Wunused-variable")
int unused;
DO_PRAGMA(GCC diagnostic pop)
