# -*- coding: utf-8 -*-
"""ambitgraph/explain.py -- the library explanation's deterministic layers.

WHAT A FILE'S PAGE CAN SAY ABOUT ITSELF WITHOUT GUESSING. Four layers, most
honest first, each a pure function of data the run artifact carries:

    layer 1   the file's OWN words (docstring / header comment), from the
              text the scan captures. The CAPTURE is the engine's (see
              text_capture.py); the RENDER is this module (own_words).
    layer 2a  the neighbourhood NAMES its documents (neighbourhood_docs).
    layer 2b  those documents' WORDS, fed by the same capture.
    layer 3   the sentence the graph already knows (graph_sentence).

⚠ ONE RENDER-OWNER FOR THE WHOLE DETERMINISTIC SET, and the reason is a
failure mode rather than tidiness: split these across two modules and one
half can become a silent fallback for the other — the page would quietly
settle for less explanation and nobody would see a gap, because a missing
layer renders as nothing. Kept together, a missing layer is a visible
absence instead.

⚠ THE EMPTY CASE IS SHIPPED, AND THAT IS WHY THESE FUNCTIONS ARE SHAPED THIS
WAY. When nothing explains a file the page says "nothing written in the code
explains this file" -- which is a CLAIM ABOUT THE USER'S CODEBASE, not a
shrug. A claim like that is only honest if every gap in the layers beneath it
is a gap they can SEE. So `neighbourhood_docs` reads the list the scan
enumerated and NOTHING ELSE: it can be empty, but it can never be wrong about
an absence it never looked for.

⚠ NO I/O, EVER, AND THE REASON IS NOT PURITY FOR ITS OWN SAKE. A filesystem
read here would break two things at once. The static export would stop being a
function of the run directory -- re-export an archived run after the repo moved
on and the same run id silently yields different words. And a run directory is
shippable on its own: exported on a machine that no longer has the repo, every
documented file would render the honest-empty sentence, printing a false fact
about the user's code. The export renders what the run RECORDED, never what the
disk says now.

⚠ AND THE MAP NEVER WRITES INTO THEIR CODE. These layers read; they do not
offer to add a description, and the empty sentence does not grow a button.
"""

from . import langs

#: Extensions this product is willing to call a document. Deliberately short:
#: a neighbourhood's prose lives in these, and widening the list widens what
#: the page will claim explains a file.
DOC_EXTENSIONS = (".md", ".rst", ".txt")

#: The extensions whose opening words the scan actually reads -- the engine's
#: one covered set, never a copy typed here. It is a COVERAGE list, not a
#: preference: for any other language a file's description is empty because
#: nothing looked, not because the author wrote nothing.
DESC_EXTENSIONS = tuple(sorted(langs.DESC_COVERED_EXTS))


def own_words(uid, desc):
    """LAYER 1 -- return what the file itself says, or nothing at all.
    Logic: a language the scan never reads answers None, so the caller offers
    the reader nothing; otherwise the words, or "" when there are none.

    @param uid: the file's repository-relative path (str)
    @param desc: the opening words the scan recorded, or None when it recorded none (str or None)
    @return: the words; "" when the scan read this language and found none; None when it reads no such language (str or None)
    """
    dot = uid.rfind(".")
    ext = uid[dot:].lower() if dot != -1 else ""      # the file's extension, "" when it has none
    if ext not in DESC_EXTENSIONS:
        # None, never "": an empty description here measures OUR coverage, and
        # "nothing written explains this file" would be false about their code
        return None
    # "" is a claim about their code: the scan read this language and the author wrote no opening words
    return desc or ""


def _folder_of(path):
    """Return the path's own folder, "" for a root-level file.

    @param path: a repo-relative path, using "/" on every platform (str)
    @return: the folder portion before the last "/", or "" when path has none (str)
    """
    return path.rsplit("/", 1)[0] if "/" in path else ""   # the part before the last "/"


def count_word(count, one, many):
    """Return the word that agrees with a count: `one` for exactly one, `many` otherwise.

    Logic: every sentence the map page's payload builder writes in Python
    chooses a noun's or a verb's number here, so a count of one reads "1 file
    imports" and every other count, zero included, keeps its plural ("0
    files", "2 files import"). The page's scripts have their own one helper,
    escape.js's countNoun.

    @param count: the number the word agrees with (int)
    @param one: the word for a count of exactly one, e.g. "file" or "is" (str)
    @param many: the word for every other count, e.g. "files" or "are" (str)
    @return: one of the two words (str)
    """
    return one if count == 1 else many


def graph_sentence(inbound_files, outbound_files):
    """Return a sentence stating what the graph already knows about this file.
    Logic: states each direction in words rather than a bare count, and keeps
    the two directions separate, since a file nothing imports (a possible
    entry point, or a leftover) and a file that imports nothing (a leaf) are
    different facts. The inbound count is the subject of its verb, so one
    file "imports or calls" this one and two files "import or call" it.

    @param inbound_files: how many distinct files import or call this one,
           not a row/edge count (int)
    @param outbound_files: how many distinct files this one reaches,
           not a row/edge count (int)
    @return: the sentence; the isolated 0-and-0 case reads as words, not bare zeroes (str)
    """
    def files_phrase(count):
        """Return count as the words "1 file" or "N files".

        @param count: the number of files to phrase (int)
        @return: "1 file" when count is 1, otherwise "N files" (str)
        """
        return "%d %s" % (count, count_word(count, "file", "files"))

    def importers(count):
        """Return the sentence's subject and verb, "1 file imports or calls" or "N files import or call".

        @param count: how many distinct files import or call this one (int)
        @return: the counted files and the verb that agrees with them (str)
        """
        return "%s %s" % (files_phrase(count),
                          count_word(count, "imports or calls", "import or call"))

    if not inbound_files and not outbound_files:
        return ("Nothing in this map imports or calls this file, and it "
                "reaches nothing.")
    if not outbound_files:
        return ("%s this one; it reaches nothing."
                % importers(inbound_files))
    if not inbound_files:
        return ("Nothing in this map imports or calls this file; it reaches "
                "%s." % files_phrase(outbound_files))
    return "%s this one; it reaches %s." % (
        importers(inbound_files), files_phrase(outbound_files))


def neighbourhood_docs(uid, enumerated_paths):
    """Return the document paths sitting beside this file, named but never linked.
    Logic: filters the scan's own list of unindexed files down to this file's
    folder and the recognized doc extensions, never touching a disk.

    @param uid: the file's repository-relative path (str)
    @param enumerated_paths: the scan's list of files it saw and did not
           index, or None (iterable of str or None)
    @return: sorted, de-duplicated, repo-relative paths in uid's own
             folder — paths, never links (list of str)
    """
    folder = _folder_of(uid)
    out = set()
    for path in enumerated_paths or ():   # or (): a None list yields no documents, not a crash
        if not isinstance(path, str):
            continue
        if not path.lower().endswith(DOC_EXTENSIONS):  # lower-cased before the extension check
            continue
        if _folder_of(path) != folder:
            continue
        out.add(path)
    return sorted(out)
