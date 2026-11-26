"""A JSON-lines file's bytes cut into its records, with every line that is not one named by position.

A JSON-lines file holds one JSON object per line. A reader that drops a line
it cannot read loses a record without a word, so the cut and the report live
here once: each reader takes the records and hands the positions on.
"""
import json

#: each reason a line is not a record, in the words a message prints for it
_REASON_WORDS = {"not_utf8": "not UTF-8", "not_json": "not JSON",
                 "not_an_object": "not an object",
                 "not_usable": "not a record this reader can use"}
_SHOWN_POSITIONS = 5        # how many positions one message names before it trails off


def parse_json_lines(data: bytes, usable=None) -> tuple:
    """Cut a JSON-lines file's bytes into its records and the lines that are not records.
    Logic: a line ends at a line feed, a carriage return and line feed, or a lone
    carriage return, as a text-mode read ends it, and nowhere else. Each line is
    decoded as UTF-8 on its own and strictly: a line that does not decode is not
    UTF-8, so no character of a record is ever replaced. A line of nothing but
    JSON's own white space is skipped, and still counted, so a position is the
    line's number in the file. Whatever the parser refuses is not JSON.
    The parser is Python's json, which also takes NaN, Infinity and -Infinity as
    numbers, so an object holding one of them is a record.

    @param data: the file's whole bytes (bytes)
    @param usable: a test a JSON object must also pass to be a record, for a
                   reader that cannot use every object; None takes them all (callable or None)
    @return: (records, unparsed) — records is every line that is a JSON
             object the reader can use, in file order (list of dict); unparsed
             is (line number counted from 1, reason) for every other non-blank
             line, the reason "not_utf8", "not_json", "not_an_object" or
             "not_usable" (list of tuple)
    """
    records, unparsed = [], []
    # the three newline forms are folded to a line feed first, so the cut below ends a line where a text read does
    lines = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n").split(b"\n")
    for number, raw in enumerate(lines, start=1):
        try:
            line = raw.decode("utf-8")
        except UnicodeDecodeError:
            unparsed.append((number, "not_utf8"))
            continue
        # blank is the white space JSON itself allows: space, tab, line feed, carriage
        # return. A separator character alone on a line is a line that is not JSON.
        if not line.strip(" \t\r\n"):
            continue
        try:
            value = json.loads(line)
        except (ValueError, RecursionError):
            # the parser's own error is a ValueError; so is a number too long to
            # convert, and brackets nested too deep raise RecursionError
            unparsed.append((number, "not_json"))
            continue
        if not isinstance(value, dict):
            unparsed.append((number, "not_an_object"))
        elif usable is not None and not usable(value):
            unparsed.append((number, "not_usable"))
        else:
            records.append(value)
    return records, unparsed


def describe_unparsed(unparsed: list) -> str:
    """Return the positions and reasons of unparsed lines in words, never a line's own text.

    @param unparsed: parse_json_lines' (line number, reason) pairs (list of tuple)
    @return: at most _SHOWN_POSITIONS of them as "line 2 not JSON, line 5 not
             an object", followed by "…" when there are more (str)
    """
    shown = ", ".join(f"line {number} {_REASON_WORDS[reason]}"
                      for number, reason in unparsed[:_SHOWN_POSITIONS])
    return shown + ("…" if len(unparsed) > _SHOWN_POSITIONS else "")
