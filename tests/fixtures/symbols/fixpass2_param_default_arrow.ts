// A known miss, disclosed in BLIND_SENTENCES rather than fixed: an arrow
// function assigned as a PARAMETER DEFAULT value sits inside the enclosing
// function's own parameter-list "(" -- discriminator 1 (nearest enclosing
// delimiter) rejects it as a type position before discriminator 2 (or its
// "= value" initializer exception) ever runs, even though a real `=`
// value follows. The sample has the shape of a render helper whose own
// parameters include `warmCache: () => Promise<void> = async () => {
// await ... },` and a `makeSurface` default of the same kind, so both
// are missed.
export const renderSnapshot = (
  items: readonly unknown[],
  makeSurface: (
    width: number,
    height: number,
  ) => { surface: string; ratio: number } = (width, height) => {
    return { surface: "s", ratio: 1 };
  },
  warmCache: () => Promise<void> = async () => {
    await Promise.resolve();
  },
) => {
  return warmCache;
};
