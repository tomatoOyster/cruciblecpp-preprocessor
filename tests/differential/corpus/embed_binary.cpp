constexpr unsigned char whole[] = {
#embed "embed.bin"
};
static_assert(sizeof(whole) == 7);
static_assert(whole[0] == 0 && whole[5] == 255);

constexpr unsigned char slice[] = {
#embed "embed.bin" gnu::offset(2) limit(3)
};
static_assert(sizeof(slice) == 3);
static_assert(slice[0] == 2 && slice[2] == 254);

constexpr unsigned char decorated[] = {
#embed "embed.bin" gnu::offset(6) limit(1) prefix(0xAA) suffix(0xBB)
};
static_assert(sizeof(decorated) == 3);
static_assert(decorated[0] == 0xAA && decorated[1] == 10 && decorated[2] == 0xBB);

constexpr unsigned char empty[] = {
#embed "embed-empty.bin" if_empty(0xCC)
};
static_assert(sizeof(empty) == 1 && empty[0] == 0xCC);

#if __has_embed("embed.bin") != 1
#error __has_embed should report a non-empty file
#endif

#if __has_embed("embed-empty.bin") != 2
#error __has_embed should report an empty file
#endif

#if __has_embed("missing-embed.bin") != 0
#error __has_embed should report a missing file
#endif

int main() { return 0; }
