# -*- coding: utf-8 -*-
"""ambitgraph/text_capture.py -- the text a scan keeps so a run directory stands alone.

THE SECRET THIS MODULE HOLDS: the shape of `results/text_capture.json` -- what
each unit's record carries, how an excerpt is bounded, which documents are kept
and how a document is associated with the units it describes. The scan reads
each file once; this module only shapes what that one read produced.

Public surface: CAPTURE_VERSION, CAPTURE_BOUNDS, build_capture.
"""
import hashlib
import re

from . import explain
from .symbols import read_leading_words

#: The artifact's shape version; it moves on any change of shape.
CAPTURE_VERSION = 2

#: The default excerpt bounds a record is cut to: lines split on "\n" only, and
#: characters counted in code points. A run may set its own pair.
CAPTURE_BOUNDS = {"lines": 200, "chars": 8000}

#: A names-file token: a maximal run of these characters. ":" belongs to the
#: class, so a line reference such as app.py:12 is one whole token.
_NAME_RUN_RX = re.compile(r"[A-Za-z0-9_./:-]+")


def _sha1_12(text):
    """Return the 12-hex sha1 the inventory records for a decoded text.

    @param text: the decoded text (str)
    @return: the first twelve hex digits of its sha1 (str)
    """
    return hashlib.sha1(text.encode()).hexdigest()[:12]   # first twelve hex digits of the hash


def cut_excerpt(text, bounds):
    """Return the excerpt the bounds allow and the bound that ended it.
    Logic: finds where the lines bound and the chars bound each end the text;
    the earlier one cuts, and when both end at the same point the chars bound
    is named. The one cut the capture and the explain task both use.

    @param text: the decoded text, as the inventory read it (str)
    @param bounds: the run's bounds, {"lines": n, "chars": n} (dict)
    @return: the excerpt and "lines", "chars" or None when nothing was cut (tuple)
    """
    line_end = 0
    for _ in range(bounds["lines"]):   # cap the number of lines scanned
        newline = text.find("\n", line_end)
        if newline == -1:
            line_end = len(text)
            break
        line_end = newline + 1
    char_end = min(len(text), bounds["chars"])   # character bound, capped at the text's length
    end = min(line_end, char_end)
    if end >= len(text):
        return text, None
    # text[:end]: cut at the earlier bound; "chars" is named on a tie
    return text[:end], ("chars" if char_end <= line_end else "lines")


def _record(text, decode, path, bounds):
    """Return one capture record: the hash, the decode, the leading words, the excerpt.

    @param text: the decoded text as the inventory holds it (str)
    @param decode: "utf-8", "utf-8-bom" or "lossy" (str)
    @param path: the repository-relative path (str)
    @param bounds: the run's excerpt bounds (dict)
    @return: the record (dict)
    """
    record = {"sha1": _sha1_12(text), "decode": decode}
    if decode == "lossy":
        # words recovered through replacement characters are not the file's words
        record["replacements"] = text.count("�")
        record["leading_words_state"] = "unread"   # lossy decode: skip leading-word reading
    else:
        dot = path.rfind(".")   # dot: the last "." position, or -1 when there is none
        # path[dot:]: the extension including the dot, or "" when there is none
        extension = path[dot:].lower() if dot != -1 else ""
        # state names whether leading words were found; words/capped apply only then
        state, words, capped = read_leading_words(text, extension)
        record["leading_words_state"] = state   # record whether leading words were found
        if state == "found":
            record["leading_words"] = words   # the leading words themselves, found in this branch
            record["capped"] = capped   # whether the leading-words capture hit its own cap
    # cut_excerpt returns (text, bound_name); both become this record's excerpt fields
    record["excerpt"], record["excerpt_bound_hit"] = cut_excerpt(text, bounds)
    return record


def _document_record(text, decode, bounds):
    """Return a document's entry: no reader runs over a document's words.

    @param text: the document's decoded text (str)
    @param decode: the document's decode state (str)
    @param bounds: the run's excerpt bounds (dict)
    @return: the entry (dict)
    """
    entry = {"sha1": _sha1_12(text), "decode": decode,
             "leading_words_state": "unread"}
    if decode == "lossy":
        entry["replacements"] = text.count("�")   # count of unicode replacement chars from a lossy decode
    entry["excerpt"], entry["excerpt_bound_hit"] = cut_excerpt(text, bounds)
    return entry


def _suffix_owners(paths):
    """Return every "/"-suffix of every unit path, mapped to the paths it ends.

    @param paths: the manifest's unit paths (iterable of str)
    @return: suffix -> the unit paths that suffix ends (dict of str to list)
    """
    owners = {}
    for path in paths:
        parts = path.split("/")
        for start in range(len(parts)):
            # "/".join(parts[start:]): every trailing suffix, from the whole
            # path (start=0) down to its last segment alone
            owners.setdefault("/".join(parts[start:]), []).append(path)
    return owners


def _named_units(text, owners):
    """Return the units a document names, each with the first token that named it.
    Logic: backslashes read as "/", maximal runs of the token class are taken,
    a leading "./" is dropped, and a token counts only when it ends exactly one
    unit's path.

    @param text: the document's readable text (str)
    @param owners: suffix -> the unit paths it ends (dict)
    @return: unit path -> the matching token, in first-match order (dict)
    """
    named = {}
    # matches runs of path-token characters after normalizing \ to /
    for token in _NAME_RUN_RX.findall(text.replace("\\", "/")):
        # token[2:]: drops a leading "./" so it doesn't break the suffix match
        token = token[2:] if token.startswith("./") else token
        units = owners.get(token, ())
        # first unique-match token for a unit wins; a later duplicate is ignored
        if len(units) == 1 and units[0] not in named:
            named[units[0]] = token   # record the token against its one matching unit
    return named


def build_capture(manifest, texts, documents, bounds=None):
    """Return the capture artifact for one scan.
    Logic: one record per manifest row from the inventory's own decode; one
    entry per eligible document; then each unit's documents -- same-folder
    ones from the engine's one neighbourhood predicate, named ones by the
    exact-unique-suffix rule.

    @param manifest: the inventory's manifest rows (list of dict)
    @param texts: unit path -> (decoded text, decode) from the same walk (dict)
    @param documents: document path -> (decoded text, decode), eligible only (dict)
    @param bounds: the run's excerpt bounds, or None for CAPTURE_BOUNDS (dict or None)
    @return: the artifact, recording the bounds it was cut to (dict)
    """
    # a copy of the run's pair, or of the default, so the artifact never shares the caller's dict
    bounds = dict(bounds or CAPTURE_BOUNDS)
    paths = [row["path"] for row in manifest]   # every manifest row's own path, in order
    doc_paths = sorted(documents)
    # texts[path] / documents[path] are (text, decode) pairs, unpacked as
    # each record function's first two positional arguments
    captures = {path: _record(*texts[path], path, bounds) for path in paths}
    docs = {path: _document_record(*documents[path], bounds) for path in doc_paths}   # unpacked (text, decode)
    owners = _suffix_owners(paths)
    # each unit starts with the documents in its own folder, by the engine's one predicate
    beside = {path: [{"doc": doc, "why": "same-folder"}
                     for doc in explain.neighbourhood_docs(path, doc_paths)]
              for path in paths}
    for doc in doc_paths:
        text = documents[doc][0]   # the document's text, the first of its (text, decode) pair
        for unit, token in _named_units(text, owners).items():   # unit, and the token that named it
            beside[unit].append({"doc": doc, "why": "names-file", "token": token})  # filed under the named unit
    for path in paths:
        # sorted by document path, a document's same-folder entry before its names-file one
        beside[path].sort(key=lambda entry: (entry["doc"], entry["why"] != "same-folder"))
    return {"v": CAPTURE_VERSION, "bounds": bounds,
            "captures": captures, "docs": docs,
            # a unit with no associated document is left out of beside_docs
            "beside_docs": {path: entries for path, entries in beside.items() if entries}}
