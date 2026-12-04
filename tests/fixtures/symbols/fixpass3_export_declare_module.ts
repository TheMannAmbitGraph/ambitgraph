// _TS_DECLARE_MODULE_DECL must accept the optional `export` prefix that its
// sibling (_TS_NAMESPACE_DECL) accepts: `export declare module X { }` has to
// be masked, since BLIND_SENTENCES claims a declare-module body is never read.
export declare module X {
  interface Y {
    ok: boolean;
  }
}

// control: `export declare namespace` (the sibling form) must stay masked.
export declare namespace Z {
  interface W {
    ok: boolean;
  }
}

// control: a real top-level declaration must still emit.
export interface RealTopLevel {
  ok: boolean;
}
