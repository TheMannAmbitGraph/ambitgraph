#include "cd_proto.h"

#ifdef CD_TRAP
static void cd_alpha(void) {
#else
static void cd_alpha(void) {
#endif
    return;
}

int cd_helper(int x) {
    return x + 1;
}
