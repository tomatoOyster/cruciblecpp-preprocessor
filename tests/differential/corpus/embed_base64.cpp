// C23 #embed with GCC gnu::base64 parameter (C++ compile check).
constexpr unsigned char hello[] = {
#embed "." gnu::base64("SGVsbG8=")
};
static_assert(sizeof(hello) == 5);
static_assert(hello[0] == 72 && hello[1] == 101 && hello[2] == 108 &&
              hello[3] == 108 && hello[4] == 111);

constexpr unsigned char concatenated[] = {
#embed "." gnu::base64("SGVs" "bG8s" "IGJhc2U2NCE=")
};
static_assert(sizeof(concatenated) == 14);
static_assert(concatenated[13] == 33);

constexpr unsigned char empty[] = {
#embed "." gnu::base64("") if_empty(0)
};
static_assert(sizeof(empty) == 1);
static_assert(empty[0] == 0);

#if __has_embed("." gnu::base64("SGVsbG8=")) != 1
#error __has_embed should find base64 data
#endif
#if __has_embed("." gnu::base64("")) != 2
#error __has_embed should report empty base64 data
#endif

int main() { return 0; }
