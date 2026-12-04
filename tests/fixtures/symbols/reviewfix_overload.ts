// A TS function overload set: two bodyless signatures sharing a name,
// then the real implementation. The set reads as ONE merged symbol,
// pointed at the IMPLEMENTATION line (line 8) -- never one symbol per
// signature line, and never one symbol kept at the FIRST (bodyless)
// signature line.
export function wrap(value: string): string;
export function wrap(value: number): number;
export function wrap(value: any): any {
    return "[" + value + "]";
}
