#ifndef CD_PROTO_H
#define CD_PROTO_H

/* Each arm opens the SAME brace; one close sits below the #endif. */
#ifdef CD_TRAP
struct cd_box {
#else
struct cd_box {
#endif
    int w;
};

int cd_helper(int x);
void cd_run(void);

#endif
