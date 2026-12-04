// Shape: a PLAIN
// `namespace`/`export namespace` block (no `declare`) is not ambient --
// unlike a `declare namespace`, it describes a real grouping this repo
// itself defines, so its members must be READABLE by the ordinary tiers.
// The sample is an exported namespace holding two exported type aliases,
// `export namespace Thread { export type Note = {...}; export type
// NoteLog = {...}; }`.
export namespace Thread {
  export type Note = {
    id: string;
    timestamp: number;
  };

  export type NoteLog = {
    id: string;
    notes: Note[];
  };
}

// control: a `declare namespace` block (WITH declare) stays ambient --
// its members must still be masked.
declare namespace jest {
  interface Expect {
    toBeWithinRange(): void;
  }
}

// control: an ordinary top-level declaration near the namespace blocks
// must still emit.
export interface RealTopLevel {
  ok: boolean;
}
