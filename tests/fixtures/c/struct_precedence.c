/* A struct-returning function definition at column 0, beside a
   genuine bodied struct type of the same tag. The function grammar
   must be tried first on every column-0 line: the second block below
   is a function (the token stream between "struct" and "{" is more
   than a bare tag), never a second type symbol for "point". */

struct point {
    int x;
    int y;
};

struct point make_point(void) {
    struct point p;
    p.x = 0;
    p.y = 0;
    return p;
}
