const codegen = `import { renderThing } from "./f1_real"`
const renderThing = a => "LOCAL" + a
export const go = () => renderThing(1)
