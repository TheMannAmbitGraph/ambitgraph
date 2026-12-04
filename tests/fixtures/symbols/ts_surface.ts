/** A named thing with an id. */
interface Named {
    id: number;
    label: string;
    onClick: (event: Event) => void;
}

type Point = {
    x: number;
    y: number;
};

type ID = string | number;

/** The three traffic-light colors. */
enum Color {
    Red,
    Green,
    Blue,
}

/** Formats an id as a display label. */
function formatId(id: number): string {
    return "#" + id;
}

class Box<T> {
    private value: T;

    constructor(value: T) {
        this.value = value;
    }

    public get(): T {
        return this.value;
    }
}

const wrap = (value: string): string => {
    return "[" + value + "]";
};
