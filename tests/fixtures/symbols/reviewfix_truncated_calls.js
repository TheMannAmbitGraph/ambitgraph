// A bare-`(`-triggered call site ("it", "describe" and
// "drawGrid" as a test suite writes them) whose argument list
// spans more than the 8-line signature window before its own closing
// paren, AND whose window boundary lands on a line that opens with "{"
// (a nested block statement inside the callback body).
// _bounded_paren_capture marks this `truncated`; the class-member guard
// must reject a truncated capture outright and never look past the
// window, where the unrelated "{" would read as proof that the call site
// is a real method with a body.
describe("counting the lines of a short poem in several ways", () => {
  const setup = 1;
  const before = 2;
  const target = 3;
  const options = 4;
  const extra = 5;
  const more = 6;
  const another = 7;
  {
    doSomething();
  }
});

it("returns zero for an empty poem and four for a quatrain", () => {
  const setup = 1;
  const before = 2;
  const target = 3;
  const options = 4;
  const extra = 5;
  const more = 6;
  const another = 7;
  {
    doSomething();
  }
});

drawGrid(board, () => {
  const setup = 1;
  const before = 2;
  const target = 3;
  const options = 4;
  const extra = 5;
  const more = 6;
  const another = 7;
  {
    doSomething();
  }
});

function realFunction(a, b) {
  return a + b;
}
