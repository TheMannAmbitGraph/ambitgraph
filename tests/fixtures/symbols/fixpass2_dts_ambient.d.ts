// The `.d.ts` rule: TypeScript treats a script-mode `.d.ts`
// file's entire top level as the AMBIENT global scope (that is precisely
// how a bare `interface Window { ... }` at top level augments the real
// global `Window` without an explicit `declare global` wrapper) -- so
// every top-level declaration in a `.d.ts` file is ambient, never a
// symbol this repo defines itself, same as if the whole file were
// wrapped in one big `declare global { }`. The sample is an invented
// global declaration file: top-level `interface Window`/`HTMLElement`/
// `Document`/`Navigator` augmentations, a type alias, and its own
// `CustomMatchers` interface.
interface Window {
  helpPanelOpen: boolean;
  announce: Function;
}

interface HTMLElement {
  pulse?: (times: number) => void;
}

interface Document extends Node {
  findAllNotes(limit: number): string[];
}

type ShelfItem = { title: string; pages: number };

interface Navigator {
  quietMode?: boolean;
}

interface CustomMatchers {
  toHaveRendered(): void;
}
