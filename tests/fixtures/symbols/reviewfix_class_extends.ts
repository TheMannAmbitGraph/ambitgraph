import { vi } from "vitest";

// Anonymous class shape (a test helper that stubs a global class) -- an
// anonymous class EXPRESSION passed as a bare call argument, sitting
// alone on its own line: "class extends Image {" has no name of its own
// -- "extends" must never be captured as if it were one.
export function stubImage(width: number, height: number) {
  vi.stubGlobal(
    "Image",
    class extends Image {
      constructor() {
        super();
        this.width = width;
        this.height = height;
      }
    },
  );
}

// same reserved-word trap on an anonymous default export.
export default class extends BaseWidget {
  render() {
    return null;
  }
}

// control: a REAL named class declaration must still emit.
class RealNamed extends Something {
  render() {
    return 1;
  }
}
