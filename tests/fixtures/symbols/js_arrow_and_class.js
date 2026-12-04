/** Formats a total as currency. */
export const formatTotal = (amount) => {
    return "$" + amount;
};

let counter = async (start) => {
    return start + 1;
};

const shape = {
    /** Computes the area. */
    area: (w, h) => {
        return w * h;
    },
    perimeter: function(w, h) {
        return 2 * (w + h);
    }
};

/** A simple counter widget. */
class Counter extends Base {
    constructor(start) {
        this.value = start;
    }

    static create(start) {
        return new Counter(start);
    }

    async increment(by) {
        this.value += by;
        return this.value;
    }

    get value() {
        return this._value;
    }

    set value(v) {
        this._value = v;
    }

    handleClick = (event) => {
        this.increment(1);
    };
}

const single = x => x + 1;
