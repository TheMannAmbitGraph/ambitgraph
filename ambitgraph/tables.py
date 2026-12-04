"""SQL/DDL awareness and the table index. No LLM, no network. This
is the tool's anti-hallucination guarantee: a table name is claimed
ONLY when a literal CREATE TABLE / ALTER TABLE statement proves it exists
somewhere in the parsed corpus -- never guessed from a bare FROM/JOIN,
never delegated to an LLM. No config key: the validated
set is derived purely from what CREATE/ALTER statements actually say.

Blanking-variant decision (the same reasoning that governs how
includes/references are blanked): SQL text lives INSIDE quoted string literals in
JSP/Java/Python/JS (`String sql = "SELECT * FROM users";`) -- symbols.py's
FULL blanking (blank_for_ext) would erase that string's content entirely,
taking every table name inside it with it. This module uses
symbols.blank_comments_only for EVERY admitted extension this engine
either has a real symbol grammar for OR names a delimiter entry for in
symbols._GRAMMARLESS_BLANK_CONFIG (see that map's own module comment for
precisely which admitted-extensions lists it claims to cover; THE MAP IS
THE LIST -- this sentence deliberately names no extensions, because a
prose enumeration drifts the moment an extension gains a grammar or a
delimiter entry and the prose copy is not updated to match: a prose copy
of a machine-readable set is a second home for one fact, and a second
home can hold a stale value): comments are blanked (a commented-out query is invisible)
but string-literal content survives (a table name inside
a quoted SQL string is visible) -- EXCEPT .html,
whose entry deliberately blanks comments only and preserves no string at
all (an apostrophe in ordinary page prose is not a string delimiter; see
that entry's own comment). For .sql files this only strips `--`/`/* */`
comments, same as scan.py's own SQL harvest. An extension named in
neither list still passes through UNBLANKED (allow_unknown=True's
fail-open posture) -- this module's own anti-hallucination
guarantee is about NAMES, never about universal comment coverage.
"""
import re
from pathlib import Path

from . import symbols as sym
from .explain import count_word

# ---------------------------------------------------------------------
# coverage.blind
# ---------------------------------------------------------------------
ZERO_DDL_BLIND_SENTENCE = (
    "no CREATE TABLE or ALTER TABLE statement was found in the parsed "
    "files, so no table name could be validated and no table reach is "
    "claimed."
)
KNOWN_LIMITATION_BLIND_SENTENCE = (
    "a CREATE TABLE statement inside a test fixture or a documentation "
    "code block would admit its table name exactly as a real schema "
    "statement does."
)
# Discloses exactly which write forms the verb pattern reads -- beside
# the CREATE-TABLE-in-fixture sentence above, always present.
INSERT_FORMS_BLIND_SENTENCE = (
    "the write verb reads four forms -- INSERT INTO (including MySQL's "
    "INSERT IGNORE INTO), REPLACE INTO, DELETE FROM, and UPDATE -- and "
    "folds a trailing ON DUPLICATE KEY UPDATE into the same INSERT, "
    "never a second write. Not read: SQLite's INSERT OR IGNORE/ABORT/"
    "FAIL/ROLLBACK INTO, a LOW_PRIORITY/DELAYED/HIGH_PRIORITY priority "
    "modifier before INTO, and an INSERT written with no INTO keyword at "
    "all (a legal MySQL form). SQLite's INSERT OR REPLACE INTO IS read, "
    "correctly, as a write -- the REPLACE INTO pattern matches inside it "
    "regardless of the leading INSERT OR."
)
# Present only when a file has such a comment; built per scan because it
# carries the count and one file name.
COMMENT_UNCLOSED_SENTENCE_PREFIX = "a block comment never closes in "


def comment_unclosed_blind_sentence(files: list) -> str:
    """Return the sentence that says some files' tails were not read.
    Logic: a block comment with no closer is read to the end of its text, so
    a table statement written after its opener is absent from this plane. The
    sentence counts the files, names the first in sorted order, and points at
    the coverage key that lists them all.

    @param files: the files whose block comment never closes, at least one (list of str)
    @return: one sentence starting with COMMENT_UNCLOSED_SENTENCE_PREFIX (str)
    """
    ordered = sorted(files)
    count = len(ordered)
    return (
        f"{COMMENT_UNCLOSED_SENTENCE_PREFIX}{count} {count_word(count, 'file', 'files')}, "
        "so no table statement after its opener was read there -- to the end "
        "of the file, or of the JSP code span that holds it. The files are "
        f"listed in coverage.comment_unclosed_files; the first is {ordered[0]}."
    )


# Present only when a file has such a string; built per scan because it
# carries the count and one file name.
STRING_UNCLOSED_SENTENCE_PREFIX = "a string never closes in "


def string_unclosed_blind_sentence(files: list) -> str:
    """Return the sentence that says some files hold a string that never closes.
    Logic: a string of a form that holds no code, whose closer is never found,
    runs to the end of its text. The text after its opener is then blanked, or
    read as though the form were not there, so a table statement after it may
    be missed or misread. The sentence counts the files, names the first in
    sorted order, and points at the coverage key that lists them all.

    @param files: the files holding such a string, at least one (list of str)
    @return: one sentence starting with STRING_UNCLOSED_SENTENCE_PREFIX (str)
    """
    ordered = sorted(files)
    count = len(ordered)
    return (
        f"{STRING_UNCLOSED_SENTENCE_PREFIX}{count} {count_word(count, 'file', 'files')}, "
        "so the text after its opener was read without knowing where the string "
        "ends -- blanked to the end of the file, or read as though the form were "
        "not there -- and a table statement after it may be missed or misread. "
        f"The files are listed in coverage.string_unclosed_files; the first is {ordered[0]}."
    )


# Present only when a file has such a string; built per scan because it
# carries the counts and one file name with its line.
STRING_READER_DECLINED_SENTENCE_PREFIX = "a string that holds code could not be closed in "


def string_reader_declined_blind_sentence(declines: dict) -> str:
    """Return the sentence that says some strings were read without their code.
    Logic: a string that holds code is ended where the language ends it. One
    the reader could not close is read instead as the same form with no hole,
    ending at its own closer -- or, when it has no closer at all and its form
    says so, as though the form were not there -- so a table statement inside
    it or after it may be missed, or text of it taken for a statement. The
    sentence counts the files
    and the places, names the first in sorted order with its first line, and
    points at the coverage key that lists them all.

    @param declines: file -> the 1-based lines its unclosed strings open on,
           at least one file (dict of str to list of int)
    @return: one sentence starting with STRING_READER_DECLINED_SENTENCE_PREFIX (str)
    """
    ordered = sorted(declines)
    file_count = len(ordered)
    place_count = sum(len(declines[uid]) for uid in ordered)   # uid: one listed file
    return (
        f"{STRING_READER_DECLINED_SENTENCE_PREFIX}{file_count} "
        f"{count_word(file_count, 'file', 'files')} ({place_count} "
        f"{count_word(place_count, 'place', 'places')}), so each such string was read "
        "as the same form with no hole, to its own closer (one with no closer at "
        "all may instead be read as though the form were not there) -- a table "
        "statement inside it, or after it, may be missed or misread. The files "
        "and lines are listed in "
        f"coverage.string_reader_declined; the first is {ordered[0]} line "
        f"{declines[ordered[0]][0]}."
    )

# A tiny reserved-word guard, checked against every _VERB_PATTERNS
# candidate name, not only a FROM-scoped one: the check in _table_sites
# below applies to every verb.
# Two ORIGINS of "never a real table name" live here together:
# - SQL keywords that can syntactically follow FROM (where, group, ...).
# - Ordinary ENGLISH words that can follow CREATE/ALTER TABLE inside a
#   natural-language sentence sitting in a string literal (never SQL,
#   never a real identifier either) -- a table literally named "for" would
#   otherwise be admitted this way. None of these are SQL keywords, so a
#   guard scoped to keywords alone would miss them; they are guarded here
#   on the same principle: a word that can never be a real table name is
#   never even a CANDIDATE, regardless of which verb pattern or context
#   produced it.
_SQL_RESERVED_AFTER_FROM = {
    "where", "group", "order", "having", "limit", "union", "select",
    "values", "dual", "set", "as", "on", "join", "left", "right",
    "inner", "outer", "cross", "using", "into",
    # English words that can follow CREATE/ALTER TABLE in prose
    "for", "if", "not", "exists", "to", "and", "or", "in", "is",
}


# schema-qualified names ("db.users", "`db`.`users`", "[db].[users]"):
# the repeated (?:\.qualifier)* group keeps only its LAST iteration's
# capture in group(2) -- exactly the "take the last dotted component"
# rule -- while group(1) alone still covers the unqualified case.
_NAME_AFTER = re.compile(
    r'^[`"\[]?([A-Za-z_][A-Za-z0-9_]*)[`"\]]?'
    r'(?:\s*\.\s*[`"\[]?([A-Za-z_][A-Za-z0-9_]*)[`"\]]?)*'
)
# a "+", %s/%d, or "{" -- concatenation/formatting evidence
_STRING_BUILT_MARKERS = re.compile(r'\+|%[sd]|\{')

# overlap suppression: a fixed-width negative lookbehind cannot see past
# variable whitespace or newlines between the two keywords of a longer
# phrase, so "ON DUPLICATE KEY\nUPDATE" or "DELETE  FROM" would slip past
# it and also fire the generic bare-verb pattern below. Recording where
# the OVERLAPPING keyword itself starts inside the longer phrase (group 1)
# -- \s+ handles any amount of whitespace including newlines -- lets the
# generic pattern be skipped at exactly those positions instead.
_DELETE_FROM_OVERLAP = re.compile(r'(?i)\bDELETE\s+(FROM)\b')
_ON_DUPLICATE_KEY_UPDATE_OVERLAP = re.compile(   # ON DUPLICATE KEY UPDATE, capturing where UPDATE starts
    r'(?i)\bON\s+DUPLICATE\s+KEY\s+(UPDATE)\b')

# (keyword regex, op, validates-the-name-into-the-known-set). Ordered so a
# more specific phrase is checked before a generic one; DELETE FROM/
# ON DUPLICATE KEY UPDATE overlaps are removed via the position-suppression
# sets above, computed once per call in _table_sites.
_VERB_PATTERNS = (
    (re.compile(r'(?i)\bCREATE\s+(?:OR\s+REPLACE\s+)?TABLE\s+'   # CREATE TABLE, both clauses optional
               r'(?:IF\s+NOT\s+EXISTS\s+)?'), "ddl", True),
    (re.compile(r'(?i)\bALTER\s+TABLE\s+'), "ddl", True),   # ALTER TABLE
    (re.compile(r'(?i)\bDROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?'), "ddl", False),   # DROP TABLE, IF EXISTS opt.
    (re.compile(r'(?i)\bINSERT\s+(?:IGNORE\s+)?INTO\s+'), "write", False),   # INSERT INTO, optionally IGNORE
    (re.compile(r'(?i)\bREPLACE\s+INTO\s+'), "write", False),   # REPLACE INTO
    (re.compile(r'(?i)\bDELETE\s+FROM\s+'), "write", False),   # DELETE FROM
    (re.compile(r'(?i)\bUPDATE\s+'), "write", False),   # bare UPDATE
    (re.compile(r'(?i)\bFROM\s+'), "read", False),   # bare FROM
    (re.compile(r'(?i)\bJOIN\s+'), "read", False),   # bare JOIN
)


def _table_sites(blanked_text: str) -> list:
    """Return every verb-keyword site found in the text, in position order.
    Logic: for each _VERB_PATTERNS match not suppressed by an overlap,
    looks for a following identifier; a reserved word after the keyword
    is never a candidate, and string-building evidence anywhere in the
    statement's tail downgrades (or, with no identifier, substitutes
    for) the match to string-built. A site with neither an identifier
    nor string-building evidence is not a table reference at all and is
    skipped -- there are exactly three real outcomes, not four.

    @param blanked_text: the file's text with comments blanked, string
           bodies intact (str)
    @return: (start_idx, op, name_or_None, string_built, validates)
             tuples, sorted by start_idx (list of tuple)
    """
    suppressed_starts = set()
    for overlap_rx in (_DELETE_FROM_OVERLAP, _ON_DUPLICATE_KEY_UPDATE_OVERLAP):
        for m in overlap_rx.finditer(blanked_text):   # m: one overlap-phrase match
            # group 1: where the overlapping keyword itself starts
            suppressed_starts.add(m.start(1))

    sites = []
    # rx: this pattern's regex; op: its read/write/ddl kind
    for rx, op, validates in _VERB_PATTERNS:
        for m in rx.finditer(blanked_text):     # m: one verb-keyword match
            if m.start() in suppressed_starts:
                continue
            line_end = blanked_text.find("\n", m.end())
            if line_end == -1:
                line_end = len(blanked_text)
            after = blanked_text[m.end():m.end() + 128]   # after: up to 128 chars past the keyword
            name_m = _NAME_AFTER.match(after)
            if name_m:
                # group(2) is the last dotted component for a schema-qualified
                # name ("db.users"); group(1) is the name for an unqualified one
                name = (name_m.group(2) or name_m.group(1)).lower()
                if name in _SQL_RESERVED_AFTER_FROM:
                    continue
                # tail: from right after the name to end-of-line
                tail = blanked_text[m.end() + name_m.end():line_end]
                if _STRING_BUILT_MARKERS.search(tail):
                    sites.append((m.start(), op, None, True, validates))
                else:
                    sites.append((m.start(), op, name, False, validates))
                continue
            # window: from right after the keyword to end-of-line
            window = blanked_text[m.end():line_end]
            if _STRING_BUILT_MARKERS.search(window):
                sites.append((m.start(), op, None, True, validates))
    sites.sort(key=lambda s: s[0])   # s: one site tuple; sort by its start_idx
    return sites


def build_tables(repo, uids: list, cache=None) -> dict:
    """Return every table site found, validated against known CREATE/ALTER names.
    Logic: pass 1 harvests the validated table-name set from CREATE/ALTER
    TABLE statements found anywhere, any file type; pass 2 marks every
    verb site found in pass 1's same per-file blanked text against that set.

    @param repo: the repository root (str or Path)
    @param uids: the files to scan (list of str)
    @param cache: the shared sym.FileCache -- when edges.py threads the
           same instance already used for symbols/includes/references,
           this file's read and comments-only blank become cache hits;
           omitted, this function builds its own throwaway cache
           (sym.FileCache or None)
    @return: {"tables": [rows...], "table_index": {...},
             "unvalidated_names": N, "blind": [sentences...]}, plus
             "comment_unclosed_files": [uids...] only when some file's block
             comment never closes, "string_reader_declined":
             {uid: [lines...]} only when some file's string that holds code
             could not be closed, and "string_unclosed_files": [uids...] only
             when some file's string that holds no code never closes (dict)
    """
    repo = Path(repo)
    cache = cache if cache is not None else sym.FileCache(repo)
    per_file = {}
    validated = set()
    comment_unclosed = []   # the files whose tail this plane did not read
    string_declines = {}    # file -> the lines of its strings read without their code
    string_unclosed = []    # the files where a string with no code never closes

    for uid in uids:
        ext = Path(uid).suffix.lower()   # ext: uid's extension (short for "extension")
        blanked = cache.blanked_comments_only(uid, ext)
        if cache.comment_unclosed(uid, ext):
            comment_unclosed.append(uid)
        if cache.string_unclosed(uid, ext):
            string_unclosed.append(uid)
        declined_lines = cache.string_reader_declined(uid, ext)
        if declined_lines:
            string_declines[uid] = declined_lines
        sites = _table_sites(blanked)
        per_file[uid] = (blanked, sites)   # keep this file's text and sites together, for pass 2
        for _start, op, name, string_built, validates in sites:   # start position unused here
            if string_built or not name:
                continue
            if validates:
                validated.add(name)
            elif op == "ddl" and ext == ".sql":
                # DROP TABLE never validates on its own EXCEPT one case:
                # .sql files additionally contribute DROP TABLE names to
                # the owners index -- so a DROP in a .sql file joins the
                # known set
                # too (a JSP/Java DROP does not; CREATE/ALTER already do,
                # from any file type, via `validates` above).
                validated.add(name)

    rows = []
    unvalidated_names = 0
    for uid in uids:
        blanked, sites = per_file[uid]   # this file's blanked text and sites, from pass 1
        for start, op, name, string_built, _validates in sites:   # validates flag unused here
            # 1-based: newlines before this site's start, plus 1
            line_no = blanked.count("\n", 0, start) + 1
            if string_built:
                rows.append({"unit": uid, "op": "unknown", "site": line_no})
            elif name in validated:
                rows.append({"unit": uid, "table": name, "op": op,
                            "site": line_no})
            else:
                unvalidated_names += 1

    rows.sort(key=lambda r: (r["unit"], r.get("table", ""), r["site"]))   # r: one row

    idx = {}   # idx: table name -> its accumulating owners/readers/writers sets (short for "index")
    for r in rows:   # r: one row
        if r["op"] == "unknown":   # a string-built site names no real table; skip it
            continue
        # entry: this table's accumulating owners/readers/writers sets, created on first sight
        entry = idx.setdefault(
            r["table"], {"ddl_owners": set(), "readers": set(), "writers": set()})
        if r["op"] == "ddl":   # this row records a ddl statement against the table
            entry["ddl_owners"].add(r["unit"])   # add this unit to the table's ddl owners
        elif r["op"] == "read":   # this row records a read against the table
            entry["readers"].add(r["unit"])   # add this unit to the table's readers
        elif r["op"] == "write":   # this row records a write against the table
            entry["writers"].add(r["unit"])   # add this unit to the table's writers

    # t, v: one table name and its accumulated owners/readers/writers sets
    table_index = {
        t: {"ddl_owners": sorted(v["ddl_owners"]),   # ddl owners, sorted into a list
           "readers": len(v["readers"]), "writers": len(v["writers"])}   # readers/writers as counts
        for t, v in sorted(idx.items())
    }

    blind = []
    if not validated:
        # no fallback to FROM/JOIN harvesting, ever -- that is exactly the
        # guess this guarantee exists to refuse
        blind.append(ZERO_DDL_BLIND_SENTENCE)
    blind.append(KNOWN_LIMITATION_BLIND_SENTENCE)
    blind.append(INSERT_FORMS_BLIND_SENTENCE)

    result = {"tables": rows, "table_index": table_index,
              "unvalidated_names": unvalidated_names, "blind": blind}
    # the list and its sentence appear only when there is such a file, so a
    # tree with none returns exactly the four keys above
    if comment_unclosed:
        blind.append(comment_unclosed_blind_sentence(comment_unclosed))
        result["comment_unclosed_files"] = sorted(comment_unclosed)
    # likewise present only when some string that holds code could not be closed
    if string_declines:
        blind.append(string_reader_declined_blind_sentence(string_declines))
        result["string_reader_declined"] = {
            uid: string_declines[uid] for uid in sorted(string_declines)}
    # likewise present only when some string that holds no code never closes
    if string_unclosed:
        blind.append(string_unclosed_blind_sentence(string_unclosed))
        result["string_unclosed_files"] = sorted(string_unclosed)
    return result


def reconcile_table_totals(tables_indexed: int, table_index: dict) -> None:
    """Raise when the reported table count and the table index disagree.
    Logic: the producer refuses to emit a self-contradicting artifact
    rather than trusting every consumer to stay complete, the same
    discipline duplication.reconcile_stats applies.

    @param tables_indexed: the table count the artifact claims (int)
    @param table_index: the table index actually built (dict)
    @raises ValueError: when tables_indexed does not equal len(table_index)
    """
    n_entries = len(table_index)
    if tables_indexed != n_entries:
        raise ValueError(
            f"table totals do not reconcile: tables_indexed="
            f"{tables_indexed} but table_index has {n_entries} "
            f"{count_word(n_entries, 'entry', 'entries')}")


# Not called by this module's own artifact, which emits per-site rows only;
# kept here so the downstream emitter imports the fold rule instead of
# re-deriving it.
def fold_unit_table_ops(rows: list) -> str:
    """Return one (unit, table) pair's verb string, folding read/write/ddl.
    Logic: combines read/write into "r"/"w"/"rw", then appends "+ddl"
    when a ddl op is also present, or returns "ddl" alone when it is the
    only op.

    @param rows: every row for exactly one (unit, table) pair (list of dict)
    @return: one of "r", "w", "rw", "r+ddl", "w+ddl", "rw+ddl", "ddl", or
             "" when rows is empty (str)
    """
    ops = {r["op"] for r in rows}   # r: one row; ops: the distinct read/write/ddl kinds it carries
    parts = []
    if "read" in ops and "write" in ops:
        parts.append("rw")
    elif "read" in ops:
        parts.append("r")
    elif "write" in ops:
        parts.append("w")
    if "ddl" in ops:
        if parts:
            parts[-1] = parts[-1] + "+ddl"   # extend the read/write letter just appended
        else:
            parts.append("ddl")
    return parts[0] if parts else ""   # the one element built above, or empty when none applied
