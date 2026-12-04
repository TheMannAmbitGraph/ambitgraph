import { attrOnlyHelper } from "./attr_target";

class Obj {}

function use(obj) {
  obj.attrOnlyHelper();
  Obj.attrOnlyHelper(obj);
}
