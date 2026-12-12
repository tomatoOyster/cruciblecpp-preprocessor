#if defined(NOT_DEFINED) && (1 / 0)
int bad;
#endif
#if (0xFFFFFFFFFFFFFFFF > 0)
int big_unsigned;
#endif
#if (1 ? 2 : (1 / 0))
int short_circuit;
#endif
