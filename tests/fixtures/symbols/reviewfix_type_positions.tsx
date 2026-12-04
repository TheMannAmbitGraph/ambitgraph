import React from "react";

// Type position 1 (a component typed through React.FC<{...}>) -- a generic
// type ARGUMENT's object type. Member arrows here are TYPE signatures,
// never real values -- must never emit as method symbols.
export const Toolbar: React.FC<{
  onOpenDialog: () => any;
  isBusy: boolean;
  refresh: () => void;
}> = React.memo((props) => {
  return null;
});

// Type position 2 (a store class's constructor) -- a
// destructured parameter's object TYPE annotation. Member arrows here
// are also TYPE signatures, never real values.
export class Store {
  private _fetch;
  private _save;

  constructor({
    fetch,
    save,
  }: {
    fetch: (ids: string[]) => Promise<{
      found: string[];
      missing: string[];
    }>;
    save: (data: { rows: string[] }) => Promise<{
      written: string[];
      missing: string[];
    }>;
  }) {
    this._fetch = fetch;
    this._save = save;
  }
}

// control: a REAL object-literal arrow method must still emit.
const handlers = {
  onClick: (event) => {
    doThing(event);
  },
  onHover: (event) => {
    doOtherThing(event);
  },
};
