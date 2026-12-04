// A generic parameter list's own constraint/default can legally contain an
// ARROW FUNCTION TYPE -- the "=>" token's own ">" half is not a closing
// angle bracket, so _skip_generic_params must not close the list on it:
// closing early would make _looks_like_real_type_alias miss the alias's
// REAL "=" just past the list's true end, and the declaration would be
// wrongly discarded as an import specifier. The two aliases below are
// invented samples of the two shapes: a conditional type over a
// function-typed constraint, written across lines (FirstArgument), and
// a function type with a function-typed constraint (HandlerShape). Both
// must come out as type symbols.
export type FirstArgument<F extends (...inputs: any) => any> = F extends (
  first: infer A,
  ...rest: any
) => unknown
  ? A
  : never;

export type HandlerShape<H extends (...inputs: any[]) => any> = (
  ...inputs: any[]
) => void;

// a generic DEFAULT (not just a constraint) that is itself an arrow type.
export type Cb<T = () => void> = { run: T };

// control: a plain (non-arrow) generic constraint/default must still
// work exactly as before.
export interface Wrapper<T extends { id: string }> {
  onPick: (v: T) => void;
}

export type Props<P = {}> = {
  onClose: () => void;
};
