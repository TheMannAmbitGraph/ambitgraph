// The module js/app.js requires.
function fmtLabel(text) {
  return String(text).trim();
}
function fmtCount(n) {
  return String(n) + " items";
}
module.exports = { fmtLabel: fmtLabel, fmtCount: fmtCount };
