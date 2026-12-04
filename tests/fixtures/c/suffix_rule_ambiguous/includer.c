/* Ambiguous suffix case: two admitted files both end with the quoted
   suffix "sub/inner.h" -- the suffix rule must refuse, never guess. */

#include "sub/inner.h"

int use_inner(void) {
    return 1;
}
