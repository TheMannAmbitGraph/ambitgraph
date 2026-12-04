// A TypeScript type-only import or export SPECIFIER, written across
// several lines so that one specifier sits alone at the start of its own
// line, has the EXACT line-start shape _TS_TYPE_DECL looks for
// ("type NAME"). The import and the export below are that multi-line
// form, `{ ..., type Name, ... } from "...";`, and neither of them
// declares a type alias: the symbol reader must emit no type for the
// specifiers.
import {
  clamp,
  type WorldSpot,
  spotAt,
  type ScreenSpot,
} from "./geometry";

export {
  type ReExported,
  RealValue,
} from "./other";

// control: a REAL type alias must still emit -- TypeScript's own grammar
// requires "=" on every real type alias, which an import/export
// specifier never carries.
export type RealAlias = {
  ok: boolean;
};

// control: a real generic type alias must still emit too.
export type GenericAlias<T> = {
  value: T;
};
