// #include with comments between the keyword and header name.
#include /* leading block */ <include_comment.h>
#include/**/<include_comment.h>
#include /* multi
line block */ <include_comment.h>
#include /* quote form */ "include_comment.h"

#if !defined(INCLUDE_COMMENT_OK)
#error include comment handling failed
#endif

int main() { return 0; }
