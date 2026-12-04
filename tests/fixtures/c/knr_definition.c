/* K&R-style old definition: name(args) then indented parameter
   declarations then a lone opening brace -- must not be read as a
   function symbol under the bounded-lookahead grammar. */
int
add(a, b)
    int a;
    int b;
{
    return a + b;
}
