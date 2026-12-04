#ifndef BACKSLASH_DEFINE_TAIL_H
#define BACKSLASH_DEFINE_TAIL_H

/* A physical line whose predecessor ends with a backslash is a
   directive/macro tail and is never read as code -- even when the
   tail line is itself definition-shaped (static + type + name + '('
   + '{'). Zero symbols may be minted from either tail below. */
#define MAKE_ADDER(name) \
static int name(int a, int b) { \
    return a + b; \
}

/* Belt case: a definition-shaped line carrying a '##' token-paste is
   refused on its own terms too, independent of the continuation
   rule. */
#define MAKE_ADDER_IMPL(name) \
static int name##_impl(int a, int b) { \
    return a + b; \
}

#endif
