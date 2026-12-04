// A typed class field whose TYPE is itself a parenthesized function type,
// with a real value initializer. The extractor's member-shape check sees
// the trailing ';' and must not treat the whole thing as a bare TYPE
// member: a real `= (e) => {...}` assignment sits between the type's own
// arrow and that ';'.
class Widget {
  handler: (e: Event) => void = (e) => {
    console.log(e);
  };

  // control: a genuine TYPE member (no initializer) must still be
  // rejected -- this is the shape the member-shape check exists to catch.
  onlyType: (x: string) => void;

  // control: untyped class-field arrow assignment still emits (a
  // different tier, _JS_FIELD_ARROW, never touched by the member-shape check).
  untypedHandler = (e) => {
    console.log(e);
  };

  // control: a typed field whose declared type is a plain reference
  // (not itself parenthesized) still emits -- also _JS_FIELD_ARROW.
  onClick: ClickHandler = (e) => {
    console.log(e);
  };
}
