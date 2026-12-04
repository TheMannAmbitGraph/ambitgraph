/* Function-pointer-returning definition: void (*f(int))(char). The
   declarator rule must name the function itself (f) -- the identifier
   inside the innermost parenthesized declarator before the following
   '(' -- never a token from the return type's own parenthesized
   pieces. */

void (*f(int x))(char c) {
    return 0;
}
