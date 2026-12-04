// Requires a sibling module by relative path.
var util = require("./util");
function bootWidget(el) {
  return util.fmtLabel(el.title);
}
