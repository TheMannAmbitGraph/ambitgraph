"""The file page shows what the file says about itself.

The run's data carries three explanation layers (own words, the documents
beside the file, the sentence the graph knows). This is where a reader meets
them: at the top of a file's own page, above the symbols.

The pins:
  * a file whose opening words the scan read shows them.
  * a file whose language the scan reads, with no opening words, gets the
    honest sentence -- a claim about the reader's code.
  * a file whose language the scan does NOT read gets a different sentence,
    naming the scan's gap. The two absences are different facts and the page must
    not spell them the same way. ⚠ THAT CLAIM IS DISTINCTNESS, so it is
    pinned by DERIVING both sentences from the module and comparing them;
    the exact copy is a separate pin, because one pin may carry one claim.
  * the documents beside a file are named; none are invented when there are
    none.
  * the graph sentence is NOT drawn: the two numbers it spelled out are
    already stated by the panels beside it, and the page states a fact once.
  * a payload whose nodes carry no explanation block still renders.
"""
import re

from ambitgraph.omniscient_next import modules_js

# The copy the page owns for each absence. These are the PRODUCT DECISION and
# nothing else: distinctness is derived from the module below, so a reword
# that changes the copy reds the copy pin, and a reword that collapses the two
# facts into one sentence reds the distinctness pin. Two claims, two pins.
READ_NO_WORDS = "No opening words written"
LANGUAGE_NOT_READ = "Opening words not read for this language"


def _library_js():
    """The shipping library module's source with comments stripped.

    Steps: take the concatenated module text, cut the library class out of it,
    then remove block and line comments so a pin cannot pass on prose."""
    js = modules_js()
    start = js.index("class LibraryView")
    end = js.index("\nclass ", start + 1) if "\nclass " in js[start + 1:] else len(js)
    body = js[start:end]
    body = re.sub(r"/\*.*?\*/", "", body, flags=re.S)
    body = re.sub(r"(?m)^\s*//.*$", "", body)
    return body


def test_the_reader_really_sees_the_module():
    """The control: a source check reading an empty string passes everything."""
    body = _library_js()
    assert "_filePage" in body and len(body) > 2000


def test_the_file_page_shows_the_files_own_words():
    body = _library_js()
    assert re.search(r"\bex\b", body), "the page reads the explanation block"
    assert ".own" in body


def _absence_sentences():
    """The two sentences the module actually renders when there are no
    opening words, read out of its own source in the order it writes them.

    Steps: slice _explainPanel out of the module body, take every lb-sub
    line the block emits, and hand them back. Derived, never retyped: a pin
    that compares two hand-typed constants compares the test file with
    itself.
    """
    body = _library_js()
    start = body.index("_explainPanel(n) {")
    block = body[start:body.index("\n  }", start)]
    return re.findall(r"""h \+= ['"]<div class="lb-sub">([^<]*)</div>["']""",
                      block)


def test_the_two_absences_are_two_different_sentences():
    """A file the scan read and found silent, and a file in a language the
    scan cannot read, are different facts. One sentence for both would tell
    every Go, Ruby, C#, Rust, Kotlin and Swift reader something false about
    their own code.

    ⚠ THE CLAIM HERE IS DISTINCTNESS, AND IT IS DERIVED. An
    `assert READ_NO_WORDS != LANGUAGE_NOT_READ` would compare two
    constants typed in this very file, so it could never fail whatever
    the module did. The sentences are read OUT OF the module instead,
    which is the only way this claim can be false in a test.
    """
    rendered = _absence_sentences()
    assert len(rendered) == 2, (
        "the block renders %d absence sentences, not two: %r"
        % (len(rendered), rendered))
    silent, unread = rendered
    assert silent and unread, "an absence renders an empty sentence"
    assert silent != unread, (
        "both absences spell the same sentence (%r), which tells a reader of "
        "an unread language something false about their own file" % silent)
    # the second names the LANGUAGE, which is what makes it the scan's gap rather
    # than a claim about the reader's code; swap the branches and this reds
    assert "language" in unread.lower()
    assert "language" not in silent.lower()


def test_the_absence_sentences_are_the_copy_the_product_chose():
    """The exact words, as their own claim.

    Separate from distinctness on purpose: a copy change should red a pin
    that says "the copy changed", not one that says "the two facts collapsed
    into one". When this reds, the constants above change with the copy --
    that is the pin moving with a decision, not a pin fighting one.
    """
    silent, unread = _absence_sentences()
    assert silent == READ_NO_WORDS
    assert unread == LANGUAGE_NOT_READ


def test_the_page_names_the_documents_beside_a_file():
    body = _library_js()
    assert ".docs" in body


def test_the_graph_sentence_is_not_drawn_because_the_panels_already_say_it():
    """The graph sentence is deliberately absent from the page.

    It said "N files import or call this one; it reaches M files" -- prose
    for two numbers the counts panel beside it already states as "files
    pointing at it" and "files it points at", and the characteristics panel
    already marks an isolated file as unlinked. A page states a fact once;
    a sentence that repeats a panel earns nothing and reads as filler.

    THE PIN IT REPLACED asserted `".graph" in body`, which pinned the
    rendering this decision removed. It is re-pointed rather than deleted
    because the removal needs a guard of its own: without one, the sentence
    comes back the next time somebody reads the payload's `ex.graph` and
    assumes an unrendered field is an oversight.

    ⚑ AND IT CARRIES ITS OWN CONTROL. "Nothing is drawn" passes trivially
    over a body that was never read, so the counts panel's two phrases are
    asserted present in the same breath: the absence is only evidence while
    the surface that replaced it is there.
    """
    body = _library_js()
    assert "files pointing at it" in body, (
        "the counts panel is missing, so an absent graph sentence proves "
        "nothing about where those numbers moved to")
    assert "files it points at" in body
    assert ".graph" not in body, (
        "the graph sentence is rendered again; its two numbers are already "
        "on the counts panel and the page would state them twice")


def test_the_pages_own_counters_name_edges_so_they_cannot_contradict_the_sentence():
    """Every counter on the file page answers "who points at it" by
    counting FILES, the same thing the header sentence counts -- never
    edges, which would let a neighbour that both includes and calls this
    file inflate a count the header's file figure does not share.

    Two readings of one question on one page is the defect: an edge-per-row
    count and a file-per-row count can read "1 file" beside "2" for the
    identical relationship, and a reader cannot tell which is wrong. So the
    module never counts edges on this page: it counts files, and names them
    as files everywhere the count appears. The kind board's own "Inbound
    edges" column, a different page answering a different question (the
    run's own edge-row figure), keeps its label.
    """
    body = _library_js()
    assert "THIS FILE REACHES" not in body
    assert "files pointing at it" in body
    assert "files it points at" in body
    assert "inbound edges" not in body
    assert "outbound edges" not in body
    # the BOARD's own column, one surface over: the run's inbound figure is a
    # row count, so its header may not read as a count of files
    assert ">Inbound</th>" not in body
    assert "Inbound edges</th>" in body


def test_a_node_without_an_explanation_block_still_renders():
    """An older payload has no ex at all. The page must guard the read rather
    than crash on a missing block."""
    body = _library_js()
    hits = re.findall(r"(n\.ex\s*(\|\||&&|\?)|const\s+ex\s*=\s*n\.ex\s*\|\|)", body)
    assert hits, "the ex read is unguarded"
