/* The mixed-language collision pair's C half: a function named
   "process", same bare name as Worker.java's method. C names must
   never enter the shared jsp/java/python definer pool -- the Java
   edge above must stay byte-identical whether or not this file is
   present in the scan. */

int process(int value) {
    return value + 1;
}
