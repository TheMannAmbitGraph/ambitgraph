/* Angle include naming a header that exists beside it in this same
   fixture tree. Angle includes are never resolved, even on an exact
   in-repo match -- position licenses drawing, name-matching does
   not. */

#include <local.h>

int use_local(void) {
    return 0;
}
