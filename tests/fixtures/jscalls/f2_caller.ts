import "./styles.css"
export { mapThing } from "./f2_real"
const mapThing = a => "LOCAL" + a
export const go = () => mapThing(1)
