/** Formats a value as a string. */
function fmt(value) {
    return String(value);
}

var Widget = {
    /** Renders the widget markup. */
    render: function(el, opts) {
        return "<div>" + el + "</div>";
    }
};

window.helper = function(a, b) {
    return a + b;
};

// duplicate name: a later 'fmt' must collapse into the first (dedup by name)
function fmt(other) {
    return String(other) + "!";
}
