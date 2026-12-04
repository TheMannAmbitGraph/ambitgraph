// Ambient declaration blocks (`declare module "..."` for two packages
// without their own typings, a wildcard module, and a `declare namespace`
// augmentation) -- ambient declarations describe
// a THIRD-PARTY package's shape or a repo-wide namespace augmentation,
// never a symbol this repo defines itself. Both bodies must be masked
// before every tier reads them.
//
// This fixture carries a plain `.ts` extension, not `.d.ts`: the `.d.ts`
// rule (every top-level declaration in a `.d.ts` file is itself ambient)
// would otherwise swallow this file's own "real top-level declarations
// still emit" control below, which is testing something else entirely
// (the declare-block MASK must not over-blank past its own span) and needs
// an ordinary, non-ambient file to prove it in.
type TagEntry = { label: "note"; bytes: Uint8Array };

declare module "tag-codec" {
  function encode(label: string, value: string): TagEntry;
  function decode(bytes: Uint8Array): { label: string; value: string };
}

declare module "tag-splitter" {
  function extract(source: Uint8Array): TagEntry[];
  export = extract;
}

declare module "*.scss";

interface CustomMatchers {
  toBeWithinRange(): void;
}

declare namespace jest {
  interface Expect extends CustomMatchers {}
  interface Matchers extends CustomMatchers {}
}

// control: real top-level declarations near/after the ambient blocks
// must still emit -- the mask must not over-blank past its own span.
function realTopLevel(x: number): number {
  return x + 1;
}
