/* GNU split definition with a static-led prior line -- qualifiers
   union across both lines before the visibility verdict, so this must
   come out file-private even though "static" never sits on the same
   physical line as the name. */

static int
gnu_hidden(int a, int b)
{
    return a * b;
}
