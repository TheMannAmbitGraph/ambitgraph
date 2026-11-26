"""The Delimited spec type -- ONE home, imported DOWNWARD by both its
consumers (ambitgraph.symbols compiles and matches it; ambitgraph.langs
declares language specs with it). It lives in its own module because
symbols imports langs at top level, so langs importing symbols back would
be a cycle -- the shared TYPE moves below both rather than either module
reaching sideways. symbols re-exports the name, so `from
ambitgraph.symbols import Delimited` remains the working spelling.
"""
import re
from functools import lru_cache

# Each closing bracket a hole may end with, and the bracket that opens its
# pair. A hole's closer is one of these keys: the hole walk counts the pairs
# of that bracket inside the hole's code, so a pair's own closing bracket
# does not end the hole.
OPENING_BRACKET_OF = {"}": "{", ")": "(", "]": "["}


def reads_by_the_walk(escapes, hole_open, closer_at_line_start):
    """Say whether a spec with these fields is read by the character walk, not the fast find.
    Logic: the fast find looks for the closer's text and knows no backslash, no
    hole and no line, so a spec that declares escapes, a hole, or a closer that
    counts only at a line's start is read by the walk; one that declares none
    of them is read by the find. The walk's routing and the refusal of a
    one-line spec that the walk would not read both ask this.

    @param escapes: whether a backslash escapes the next character (bool)
    @param hole_open: the hole's opening marker or markers, empty for none (str or tuple)
    @param closer_at_line_start: whether the closer counts only at a line's start (bool)
    @return: True when the walk reads the spec (bool)
    """
    return bool(escapes or hole_open or closer_at_line_start)


def _markers(hole_open):
    """Return a spec's hole opener as a tuple of markers.

    @param hole_open: one marker, or a tuple of markers (str or tuple of str)
    @return: the markers, one or several (tuple of str)
    """
    return (hole_open,) if isinstance(hole_open, str) else hole_open


# The text a hole opener or an escape marker writes where the opener's capture goes,
# exactly as a closer does.
CAPTURE_PLACE = "%s"


class Delimited(object):
    """A delimited-span spec, its fields addressed by name rather than position.
    Logic: frozen and hashable (the spec compiler is lru_cache'd; a spec is a constant
    of its language); named fields cannot be misread by position; holes are declared
    per spec, since a verbatim form's `{` is literal content, not code. The closer, and
    a hole opener or escape marker that writes the capture place, are built from the
    text the opener captured (see for_capture).
    """

    __slots__ = ("pattern", "closer", "doubled_closer_escapes",
                 "strict_unterminated", "escapes", "hole_open", "hole_close",
                 "hole_nested", "hole_quotes", "single_line", "quoted_string",
                 "doubled_hole_escapes", "closer_at_line_start",
                 "unclosed_falls_through", "closer_ends_a_run",
                 "hole_crosses_lines", "strict_hole_quotes", "escape_marker",
                 "escape_stops_at_line_end")

    def __init__(self, pattern, closer, doubled_closer_escapes=False,
                 strict_unterminated=False, escapes=False, hole_open="",
                 hole_close="", hole_nested=(), hole_quotes=(),
                 single_line=False, quoted_string=False,
                 doubled_hole_escapes=False, closer_at_line_start=False,
                 unclosed_falls_through=False, closer_ends_a_run=False,
                 hole_crosses_lines=False, strict_hole_quotes=False,
                 escape_marker="", escape_stops_at_line_end=False):
        """Build a frozen spec, rejecting any construction that would be silently misread.

        @param pattern: the span opener, a regex pattern compiled by the
               spec compiler (str)
        @param closer: the span's exact closing text, a %-template filled
               from the opener's own capture (str)
        @param doubled_closer_escapes: whether a doubled closer is the
               span's own escape for a literal closer (bool)
        @param strict_unterminated: whether an unterminated span is
               reported to the caller as strictly unterminated (bool)
        @param escapes: whether a backslash before any character is
               honored and skipped during the closer scan (bool)
        @param hole_open: the interpolation hole's opening marker, or a
               tuple of markers that each open it, tried in order;
               declared together with hole_close or not at all; a marker
               holding the capture place `%s` is filled from the opener's
               capture, as the closer is (str or tuple of str)
        @param hole_close: the interpolation hole's closing marker, one
               closing bracket (a key of OPENING_BRACKET_OF), declared
               together with hole_open or not at all (str)
        @param hole_nested: the spec set a hole's own nested literals
               match against; empty means every spec passed in (tuple)
        @param hole_quotes: the quote characters recognized as opening an
               escape-aware quoted span inside a hole (tuple)
        @param single_line: whether the closer scan stops at the first
               newline; needs a spec the character walk reads -- one with
               escapes, a hole or a line-start closer (bool)
        @param quoted_string: whether the form is a quoted string, whose
               delimiters are blanked with its body where strings are
               blanked; off, the delimiters stay as code there (bool)
        @param doubled_hole_escapes: whether a doubled hole opener in the
               body is the form's own spelling of that opener as text
               (C#'s `{{`), so it opens no hole; off, it opens one (bool)
        @param closer_at_line_start: whether the closer counts only at the
               start of a line, after optional spaces or tabs, and with no
               identifier character after it (a PHP heredoc's identifier);
               such a spec is always read by the character walk (bool)
        @param unclosed_falls_through: whether a span that runs to the end
               of the text without its closer is not taken at all, its
               opener left to the readings after this one at the same
               position, as a reader that knows no such form reads it; off,
               the span is taken to the end of the text (bool)
        @param closer_ends_a_run: whether a closer met inside a longer run
               of its one character closes the span at the run's end, the
               run's first characters being text -- Kotlin's raw string
               (bool)
        @param hole_crosses_lines: whether a single_line form's hole may
               cross lines while the form's own text may not (bool)
        @param strict_hole_quotes: whether a hole quote that its line ends
               before it closes fails the hole, so the span cannot be
               closed; off, the quoted span ends at the line and the hole
               reads on (bool)
        @param escape_marker: the text an escape begins with, the one
               character after it being escaped; it may hold the capture
               place `%s`, filled from the opener's capture; empty means a
               bare backslash; declared only with escapes (str)
        @param escape_stops_at_line_end: whether a single_line form's escape
               may not take a line feed, so a backslash before the line end
               escapes nothing and the form ends at its line; off, the
               escape takes the line feed as it takes any character;
               declared only with single_line and escapes (bool)
        @raises TypeError: when a flag parameter is not a bool
        @raises ValueError: when hole_open and hole_close are not declared
               together, hole_open is neither one marker nor a tuple of
               non-empty markers, hole_close is not one closing bracket,
               single_line is set on a spec the character walk does not
               read, closer_ends_a_run is set for a closer that is not one
               character repeated or an opener that captures,
               hole_crosses_lines is set for a form that is not
               single_line or has no hole, strict_hole_quotes is set
               with no hole quotes, escape_marker is not text or is
               declared without escapes, escape_stops_at_line_end is set for
               a form that is not single_line or honours no escape, or a hole
               opener or escape marker holds the capture place while the
               opener captures nothing
        """
        for name, flag in (("doubled_closer_escapes", doubled_closer_escapes),
                           ("strict_unterminated", strict_unterminated),
                           ("escapes", escapes),
                           ("single_line", single_line),
                           ("quoted_string", quoted_string),
                           ("doubled_hole_escapes", doubled_hole_escapes),
                           ("closer_at_line_start", closer_at_line_start),
                           ("unclosed_falls_through", unclosed_falls_through),
                           ("closer_ends_a_run", closer_ends_a_run),
                           ("hole_crosses_lines", hole_crosses_lines),
                           ("strict_hole_quotes", strict_hole_quotes),
                           ("escape_stops_at_line_end", escape_stops_at_line_end)):
            # name, flag: each flag field paired with its own attribute name
            if not isinstance(flag, bool):
                raise TypeError(
                    "Delimited.%s must be a bool, got %r (%s). A value "
                    "shifted into a flag is a SILENT behaviour change at "
                    "scan time; this is the loud one, at construction."
                    % (name, flag, type(flag).__name__))
        # several markers: each one non-empty text. The first marker that matches
        # opens the hole, so an empty one, matching everywhere, would hide every
        # marker after it and the form would open no hole; a non-text one would
        # fail mid-scan
        if isinstance(hole_open, tuple) and not all(
                isinstance(marker, str) and marker for marker in hole_open):
            raise ValueError(
                "hole_open's markers must each be non-empty text, got %r"
                % (hole_open,))
        if not isinstance(hole_open, (str, tuple)):
            raise ValueError(
                "hole_open must be one marker or a tuple of markers, got %r (%s)"
                % (hole_open, type(hole_open).__name__))
        # bool(): True exactly when the marker, or the tuple of markers, is non-empty
        if bool(hole_open) != bool(hole_close):
            raise ValueError(
                "hole_open and hole_close are declared together or not at "
                "all; a half-declared hole would open spans it cannot close")
        if hole_close and hole_close not in OPENING_BRACKET_OF:
            raise ValueError(
                "hole_close must be one closing bracket (%s), got %r: the "
                "hole walk counts the bracket pairs inside a hole by the "
                "bracket that closes it, and a hole closed by anything else "
                "would be walked without that count -- ended at the first "
                "closer that belongs to the code inside it"
                % (", ".join(sorted(OPENING_BRACKET_OF)), hole_close))
        if single_line and not reads_by_the_walk(escapes, hole_open, closer_at_line_start):
            raise ValueError(
                "single_line needs a spec the character walk reads -- one "
                "with escapes, a hole or a closer that counts only at a "
                "line's start; with none of these, the spec takes the fast "
                "find-loop, which has no newline arm, so the axis would be "
                "accepted and silently unenforced -- a missing same-line "
                "closer found on a later line would cross the very newline "
                "this axis exists to stop at. It is refused at construction.")
        # the closer with its capture's place removed: the text every closer
        # of this spec ends with
        closer_text = closer.replace("%s", "")
        if closer_ends_a_run and (len(set(closer_text)) != 1 or re.compile(pattern).groups):
            raise ValueError(
                "closer_ends_a_run needs a closer that is one character "
                "repeated and an opener that captures nothing, got %r and %r: "
                "a run is of one character, so a closer holding any other -- "
                "written or captured -- could never be found inside one"
                % (pattern, closer))
        if hole_crosses_lines and not (single_line and hole_open):
            raise ValueError(
                "hole_crosses_lines governs the hole of a single_line form; "
                "on any other form a hole already crosses lines, so the field "
                "would be accepted and mean nothing")
        if escape_stops_at_line_end and not (single_line and escapes):
            raise ValueError(
                "escape_stops_at_line_end governs the escape of a single_line "
                "form that honours escapes; on any other form it would be "
                "accepted and mean nothing")
        if strict_hole_quotes and not hole_quotes:
            raise ValueError(
                "strict_hole_quotes governs the quotes a hole declares; with "
                "no hole_quotes it would be accepted and mean nothing")
        if not isinstance(escape_marker, str):
            raise ValueError(
                "escape_marker must be text, got %r (%s)"
                % (escape_marker, type(escape_marker).__name__))
        if escape_marker and not escapes:
            raise ValueError(
                "escape_marker names the text an escape begins with; on a form "
                "that honours no escape it would be accepted and mean nothing")
        captures = re.compile(pattern).groups   # how many groups the opener captures
        for name, text in (("hole_open", "".join(_markers(hole_open))),
                           ("escape_marker", escape_marker)):
            if CAPTURE_PLACE in text and not captures:
                raise ValueError(
                    "%s holds the capture place %r but the opener %r captures "
                    "nothing, so it could never be filled"
                    % (name, CAPTURE_PLACE, pattern))
        object.__setattr__(self, "pattern", pattern)
        object.__setattr__(self, "closer", closer)
        object.__setattr__(self, "doubled_closer_escapes",
                           doubled_closer_escapes)
        object.__setattr__(self, "strict_unterminated", strict_unterminated)
        object.__setattr__(self, "escapes", escapes)
        object.__setattr__(self, "hole_open", hole_open)
        object.__setattr__(self, "hole_close", hole_close)
        object.__setattr__(self, "hole_nested", tuple(hole_nested))
        object.__setattr__(self, "hole_quotes", tuple(hole_quotes))
        object.__setattr__(self, "single_line", single_line)
        object.__setattr__(self, "quoted_string", quoted_string)
        object.__setattr__(self, "doubled_hole_escapes", doubled_hole_escapes)
        object.__setattr__(self, "closer_at_line_start", closer_at_line_start)
        object.__setattr__(self, "unclosed_falls_through", unclosed_falls_through)
        object.__setattr__(self, "closer_ends_a_run", closer_ends_a_run)
        object.__setattr__(self, "hole_crosses_lines", hole_crosses_lines)
        object.__setattr__(self, "strict_hole_quotes", strict_hole_quotes)
        object.__setattr__(self, "escape_marker", escape_marker)
        object.__setattr__(self, "escape_stops_at_line_end", escape_stops_at_line_end)

    def __setattr__(self, *a):
        """Refuse any attribute assignment; a Delimited is frozen after construction.

        @param a: the assignment call's own name and value arguments, ignored (tuple)
        @raises AttributeError: always
        """
        raise AttributeError("Delimited is frozen")

    def _key(self):
        """Return every field as one tuple, for equality and hashing.

        @return: the fields in __slots__ order (tuple)
        """
        return (self.pattern, self.closer, self.doubled_closer_escapes,
                self.strict_unterminated, self.escapes, self.hole_open,
                self.hole_close, self.hole_nested, self.hole_quotes,
                self.single_line, self.quoted_string, self.doubled_hole_escapes,
                self.closer_at_line_start, self.unclosed_falls_through,
                self.closer_ends_a_run, self.hole_crosses_lines,
                self.strict_hole_quotes, self.escape_marker,
                self.escape_stops_at_line_end)

    def for_capture(self, capture):
        """Return this spec with its hole opener and escape marker filled from an opener's capture.
        Logic: a spec whose markers hold no capture place is returned itself, so it is
        read exactly as declared; otherwise a frozen copy with the place filled is built
        once per capture and reused.

        @param capture: the text the opener's group matched, empty when it has none (str)
        @return: this spec, or its copy with the markers filled (Delimited)
        """
        if CAPTURE_PLACE not in "".join(_markers(self.hole_open)) + self.escape_marker:
            return self
        return _bound_to_capture(self, capture)

    @property
    def takes_the_walk(self):
        """Whether this spec is read by the character walk rather than the fast find.

        @return: reads_by_the_walk of this spec's own fields (bool)
        """
        return reads_by_the_walk(self.escapes, self.hole_open, self.closer_at_line_start)

    def __hash__(self):
        """Return the spec's hash, derived from every field.

        @return: the hash of _key() (int)
        """
        return hash(self._key())

    def __eq__(self, other):
        """Return whether other is a Delimited with identical fields.

        @param other: the value to compare against (object)
        @return: True when other is a Delimited and _key() matches (bool)
        """
        return isinstance(other, Delimited) and self._key() == other._key()

    def __repr__(self):
        """Return a short repr naming only the spec's pattern and closer.

        @return: "Delimited(pattern, closer, ...)" (str)
        """
        return "Delimited(%r, %r, ...)" % (self.pattern, self.closer)


def _filled(text, capture):
    """Return a marker with its capture place filled, or the marker itself when it holds none.

    @param text: a hole opener or escape marker (str)
    @param capture: the text the opener captured (str)
    @return: the marker as this span spells it (str)
    """
    return text % capture if CAPTURE_PLACE in text else text


@lru_cache(maxsize=64)
def _bound_to_capture(spec, capture):
    """Return a copy of spec whose hole opener and escape marker are filled from one capture.

    @param spec: a spec whose markers hold the capture place (Delimited)
    @param capture: the text the opener captured (str)
    @return: the filled copy, every other field unchanged (Delimited)
    """
    fields = {name: getattr(spec, name) for name in Delimited.__slots__}   # each field by its name
    filled_markers = tuple(_filled(marker, capture) for marker in _markers(spec.hole_open))
    fields["hole_open"] = filled_markers[0] if isinstance(spec.hole_open, str) else filled_markers
    fields["escape_marker"] = _filled(spec.escape_marker, capture)
    return Delimited(**fields)
