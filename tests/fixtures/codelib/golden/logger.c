/* Rolling logger for the demo tools.
   A block comment may mention a "quoted word" and even a // marker;
   neither opens anything -- the whole span is one comment. */
#include <stdio.h>

#define LOG_CAPACITY 64

struct log_line {
    int level;
    const char *text;
};

static struct log_line ring[LOG_CAPACITY];
static int next_slot = 0;  // wraps modulo LOG_CAPACITY

/* The format string below contains comment markers INSIDE a string
   literal: they are payload, never comments. */
const char *log_banner = "boot // not a comment /* also not */ done";

int log_append(int level, const char *text)
{
    if (level < 0) {
        return -1; /* refused: negative levels are reserved */
    }
    ring[next_slot].level = level;
    ring[next_slot].text = text;
    next_slot = (next_slot + 1) % LOG_CAPACITY;
    return next_slot;
}

#if LOG_CAPACITY > 32
int log_is_large(void) { return 1; }
#else
int log_is_large(void) { return 0; }
#endif
