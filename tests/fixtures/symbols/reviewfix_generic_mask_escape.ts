// Generic-brace shape -- a mask that anchors on the FIRST "{" it
// finds after the declaration name, which can sit INSIDE the generic
// parameter list's own constraint/default rather than the real body.
// The shapes below: a generic default that is an empty object type
// (`type Props<P = {}> = {`) and a multi-line generic list whose
// constraints carry object types (`Tables<... | { schema: ... }, ...>`).
interface Wrapper<T extends { id: string }> {
    onPick: (v: T) => void;
}

type Props<P = {}> = {
    label: string;
    onClose: () => void;
} & P;

type Tables<
    Name extends { schema: string } | string,
    Key extends Name extends { schema: string } ? string : never = never,
> = Name extends { schema: string } ? Key : never;
