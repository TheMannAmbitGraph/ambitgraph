/* Suffix rule: a two-segment quoted include with no file at that
   exact relative path, but exactly one admitted file in the tree
   whose path ends with the quoted suffix. */

#include "sub/inner.h"

int use_inner(void) {
    return inner_value();
}
