import { valueNotCalledHelper } from "./value_target";

function use(array) {
  return array.map(valueNotCalledHelper);
}
