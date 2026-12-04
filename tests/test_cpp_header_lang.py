"""A `.h` file's language is a PER-FILE fact, not an extension.

WHY THIS EXISTS. `langs.py` gives C `naming_exts={".c", ".h"}`, so by
extension alone every header is read by the C grammar at brace depth 0 -- and
C++ headers put everything inside `namespace {}`, so a C++ header read that
way mints a small fraction of the rows the C++ grammar mints from it.

THE PREDICATE: the tag IS the divergence, and only ADDITIONS license `cpp`.
A LOST or CHANGED row means the C++ reader is not a superset of the C reader
here, so the premise the flip rests on is broken and the header keeps `c`.
A raise from either grammar is a REFUSAL, also `c`. The conservative tag is
always `c` -- nothing the C grammar reads in a header can stop being read.

Over a library's headers, most flip to `cpp` and lose no row, and a C API
header the library ships beside them correctly stays `c`, reading the same
rows either way.
"""
from pathlib import Path

from ambitgraph import edges, symbols as sym
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory

CPP_HEADER = ("namespace shapes {\n"
              "class Widget {\n"
              " public:\n"
              "  int width() const { return width_; }\n"
              " private:\n"
              "  int width_ = 0;\n"
              "};\n"
              "}\n")

# A header written to be compiled as C by C consumers: the canonical linkage
# guard, prototypes, and -- LOAD-BEARING -- a file-scope DEFINITION. THE
# CONTROL.
#
# THE DEFINITION IS WHY THIS CONTROL CAN FAIL. Prototypes mint nothing (a
# declaration-only file is one of C's own blind sentences), so a control made
# of prototypes alone compares 0 rows against 0 rows and passes whatever the
# predicate does. With the definition, the two tests below compare 1 row
# against 1 row, and the superset test has a row to lose.
C_HEADER = ('#ifndef WIDGET_H\n'
            '#define WIDGET_H\n'
            '#ifdef __cplusplus\n'
            'extern "C" {\n'
            '#endif\n'
            'int widget_open(const char* name);\n'
            'void widget_close(int handle);\n'
            'static int widget_default(void) { return 16; }\n'
            '#ifdef __cplusplus\n'
            '}\n'
            '#endif\n'
            '#endif\n')


def _write(root, rel, text):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")
    return p


def _artifact(root):
    cfg = ScanConfig()
    inv = build_inventory(Path(root), cfg)
    return sym.build_symbols_artifact(Path(root), inv["manifest"], cfg)


def _row(art, uid):
    return next(f for f in art["files"] if f["uid"] == uid)


def test_a_cpp_header_is_read_as_cpp():
    """REVERT-RED: return "c" unconditionally from classify_header_lang and
    this goes red -- the verdict is `c` and the class row never appears."""
    assert sym.classify_header_lang(CPP_HEADER) == "cpp"


def test_a_c_header_stays_c():
    """THE CONTROL, and it is the half that keeps the flip honest. A pure-C
    prototypes header must NOT flip: the C++ grammar adds nothing over it,
    so there is no divergence to license the tag.

    REVERT-RED: return "cpp" unconditionally and this goes red."""
    assert sym.classify_header_lang(C_HEADER) == "c"


def test_the_flip_needs_the_cpp_reader_to_LOSE_nothing():
    """THE SUPERSET GATE, which is what bounds a wrong flip's cost. If the
    C++ grammar ever drops a row the C grammar minted, the premise is broken
    and the header keeps `c` -- counted, never silent.

    REVERT-RED: drop the `if lost or changed` branch from
    classify_header_lang and this goes red with the verdict `cpp`."""
    before = sym.CPP_HEADER_COUNTS.get("cpp_header_not_a_superset", 0)
    real = sym.extract_cpp_symbols
    try:
        sym.extract_cpp_symbols = lambda raw: []      # loses everything
        assert sym.classify_header_lang(C_HEADER) == "c"
    finally:
        sym.extract_cpp_symbols = real
    assert sym.CPP_HEADER_COUNTS["cpp_header_not_a_superset"] == before + 1


def test_a_raising_grammar_is_a_refusal_not_evidence():
    """An error is never readable as evidence of a language. The header
    keeps the conservative tag and the refusal is COUNTED -- an uncounted
    refusal is indistinguishable from a clean C header.

    REVERT-RED: let the exception propagate and this goes red with an
    error instead of a verdict."""
    before = sym.CPP_HEADER_COUNTS.get("cpp_header_classify_refused", 0)
    real = sym.extract_cpp_symbols

    def _boom(raw):
        raise RuntimeError("grammar exploded")

    try:
        sym.extract_cpp_symbols = _boom
        assert sym.classify_header_lang(CPP_HEADER) == "c"
    finally:
        sym.extract_cpp_symbols = real
    assert sym.CPP_HEADER_COUNTS["cpp_header_classify_refused"] == before + 1


def test_the_artifact_row_and_the_extraction_agree(tmp_path):
    """END TO END, and the pin that a flipped tag is not merely a LABEL:
    the row says `cpp` AND the rows are the C++ grammar's.

    REVERT-RED: stop passing `lang=` to symbols_for_text in the artifact
    loop and this goes red -- the row still says `cpp` while carrying the C
    grammar's zero rows, which is the split view in its purest form."""
    _write(tmp_path, "widget.h", CPP_HEADER)
    art = _artifact(tmp_path)
    row = _row(art, "widget.h")
    assert row["lang"] == "cpp"
    names = {s["name"] for s in row.get("symbols") or []}
    assert "shapes::Widget" in names, (
        "tag flipped but the C grammar still ran: %s" % sorted(names))


def test_a_c_header_is_byte_unaffected_end_to_end(tmp_path):
    """The other direction of the same pin: a pure-C header's row is exactly
    what the C grammar alone mints for it."""
    _write(tmp_path, "widget.h", C_HEADER)
    art = _artifact(tmp_path)
    row = _row(art, "widget.h")
    assert row["lang"] == "c"
    names = {s["name"] for s in row.get("symbols") or []}
    assert names == {"widget_default"}, sorted(names)


def test_the_blanking_follows_the_flip(tmp_path):
    """THE SEAM THAT A LABEL-ONLY CHANGE WOULD MISS. C's blank config has no
    raw-string `delimited` entry, so a flipped header blanked as C leaves
    `R"(...)"` BODIES LIVE in the code view -- every downstream reader then
    treats string content as code. The cache resolves the lang once and both
    the blanker and the extractor read that one decision.

    THE RAW STRING'S BODY CONTAINS A QUOTE, and that is the whole fixture.
    With a balanced body, C's naive `"`-to-`"` blanking happens to blank the
    same span and the mutation stays green. With an interior quote, C's
    parse desynchronises and leaves the middle as LIVE CODE while C++
    blanks the whole token:
        C   -> const char* k = R     int not_a_symbol(void);     ;
        C++ -> const char* k = R"(                             )";

    REVERT-RED: drop the `lang=` argument in FileCache.blanked_for_ext and
    this goes red -- `not_a_symbol` survives blanking as live code."""
    src = (CPP_HEADER +
           'const char* k = R"(x" int not_a_symbol(void); "y)";\n')
    _write(tmp_path, "widget.h", src)
    cache = sym.FileCache(tmp_path)
    assert cache.lang_of("widget.h", ".h") == "cpp"
    blanked = cache.blanked_for_ext("widget.h", ".h")
    assert "not_a_symbol" not in blanked, (
        "a raw-string body survived blanking -- the header was blanked "
        "with the C config after being read as C++")


def test_every_other_extension_resolves_exactly_as_before(tmp_path):
    """THE HEADER CLASSIFICATION IS SCOPED TO ONE EXTENSION. `.c`, `.cc`
    and `.hpp` must not pay a classification, and must not change tag.

    REVERT-RED: widen CPP_AMBIGUOUS_HEADER_EXTS to include `.c` and this
    goes red -- a `.c` file that happens to satisfy the predicate would be
    read by the C++ grammar."""
    cache = sym.FileCache(tmp_path)
    _write(tmp_path, "a.c", C_HEADER)
    _write(tmp_path, "b.cc", CPP_HEADER)
    _write(tmp_path, "c.hpp", CPP_HEADER)
    assert cache.lang_of("a.c", ".c") == "c"
    assert cache.lang_of("b.cc", ".cc") == "cpp"
    assert cache.lang_of("c.hpp", ".hpp") == "cpp"
    assert ".c" not in sym.CPP_AMBIGUOUS_HEADER_EXTS
    assert sym.CPP_AMBIGUOUS_HEADER_EXTS == frozenset({".h"})


def test_the_verdict_is_memoised_per_file(tmp_path):
    """The predicate runs BOTH grammars, so an unmemoised resolver would
    pay that cost once per blanking mode per header. Pinned by counting
    classifications, not by timing."""
    _write(tmp_path, "widget.h", CPP_HEADER)
    cache = sym.FileCache(tmp_path)
    calls = []
    real = sym.classify_header_lang
    try:
        sym.classify_header_lang = lambda raw: (calls.append(1), real(raw))[1]
        cache.lang_of("widget.h", ".h")
        cache.blanked_for_ext("widget.h", ".h")
        cache.blanked_comments_only("widget.h", ".h")
        cache.blanked_for_gate_matching("widget.h", ".h")
    finally:
        sym.classify_header_lang = real
    assert len(calls) == 1, "classified %d times, expected once" % len(calls)


def test_a_flipped_header_joins_the_cpp_definer_pool(tmp_path):
    """WHY THE FLIP MATTERS DOWNSTREAM, and the second-order gap it closes
    at the root: class rows live in HEADERS. With headers read as C, 46
    class rows are invisible and 67 out-of-line members misfile as
    NAMESPACE free functions -- which the namespace tier makes drawable.

    REVERT-RED: return "c" from classify_header_lang and this goes red --
    `shapes::Widget` is not a known type, so `shapes::Widget::area` is
    classified a namespace function."""
    _write(tmp_path, "widget.h", CPP_HEADER)
    _write(tmp_path, "widget.cc",
           "namespace shapes {\nint Widget::area() const { return 1; }\n}\n")
    art = _artifact(tmp_path)
    _drawable, cls_held, ns_held = edges.build_cpp_definer_maps(art["files"])
    assert "area" in cls_held, "an out-of-line member misfiled as namespace"
    assert "area" not in ns_held
