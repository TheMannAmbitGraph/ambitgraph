import { shadowedFn } from "./shadow_target";

function wrapper(shadowedFn) {
  shadowedFn();
}

function outside() {
  shadowedFn();
}
