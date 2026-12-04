/* Conditional-branch duplicates: two definition sites for the same
   name "g", one per preprocessor branch. Both branches are read as
   live text (never evaluated) and each definition site is listed --
   never deduped, never tripled. */

#ifdef TRAP_A

int g(void) {
    return 1;
}

#else

int g(void) {
    return 2;
}

#endif
