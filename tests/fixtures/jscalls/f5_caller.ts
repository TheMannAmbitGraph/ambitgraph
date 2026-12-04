const x = 1
const s = `outer ${`inner import { nThetaFn } from "./f5_target"`} end`
const nThetaFn = a => a
export const go = () => nThetaFn(1)
