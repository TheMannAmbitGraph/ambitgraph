#ifndef LINKAGE_BLOCK_H
#define LINKAGE_BLOCK_H

/* A typedef wrapped in extern "C" { ... }. The linkage brace opens
   linkage, not scope, and must be transparent to depth computation --
   otherwise the typedef below sits at depth 1 and is silently
   dropped. */

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    int code;
} lb_status;

#ifdef __cplusplus
}
#endif

#endif
