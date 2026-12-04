#include "proto.h"

/* The same name called inside a function body sits at brace depth
   >= 1 -- a real call site, counted here rather than in proto.h. */
int run(int n) {
    return helper_a(n);
}
