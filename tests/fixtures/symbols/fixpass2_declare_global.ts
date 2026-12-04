// A `declare global { }` block is ambient too -- it augments
// the GLOBAL scope (built-in types like `Window`), never a symbol this
// repo defines itself. The sample augments two built-in global
// interfaces inside one `declare global` block: `Window`, with a
// property a page script would hang on it, and `WindowEventMap`, with
// one extra event name. Neither interface is this repo's own symbol.
declare global {
  interface Window {
    widgetKit: string;
  }

  interface WindowEventMap {
    beforeinstallprompt: Event;
  }
}

// control: an ordinary top-level declaration after the declare-global
// block must still emit.
export function realFunction(x: number): number {
  return x + 1;
}
