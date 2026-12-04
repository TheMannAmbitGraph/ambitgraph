// A plain `module Foo { }` (the old TS "internal module" spelling, no
// `declare`) is decided EXACTLY like a plain `namespace Foo { }` -- not
// ambient, members readable: the two spellings stay consistent even
// though bare `module` is rarely written.
module Foo {
  export type Bar = {
    ok: boolean;
  };
}
