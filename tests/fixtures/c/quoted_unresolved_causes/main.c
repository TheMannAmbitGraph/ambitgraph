/* The other two unresolved causes: a quoted target whose basename is
   on the C standard-header fixed list (system), and a quoted target
   with no admitted in-repo candidate at all (absent). */

#include "stdio.h"
#include "generated_config.h"

int use_config(void) {
    return 0;
}
