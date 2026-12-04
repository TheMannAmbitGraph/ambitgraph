"""An extracted NAME is compared against the SOURCE LINE it came from.

Counts, structure, digests and reverts are all name-blind, so
`class KVSTORE_EXPORT KV {` could extract as `kvstore::KVSTORE_EXPORT` and
still pass them. This check catches a name that appears nowhere in the
source. Three rules are pinned:

- the export macro must not become the class name. The name is the LAST
  QUALIFIED-IDENTIFIER in the head, not the first token after the keyword.
- a class header whose body brace sits on a later line must still extract
  its symbol -- zero symbols means no divergence, so the file would
  otherwise be tagged `c`.
- zero-from-both is not a verdict by agreement: a header NEITHER grammar
  can read is classified by its own C++-only constructs.

SAMPLING NOTE, and it is the difference between a check and a ritual: these
fixtures are the MACRO-BEARING shapes specifically. A random draw over a
real corpus mostly hits macro-free classes and passes vacuously, so the
sample is chosen by the shape that triggers the defect.
"""
import re

from ambitgraph import symbols as sym

# Each case is a shape that libraries with an export macro commonly write.
NAME_CASES = [
    # (label, source, the name a reader must see)
    ("bare class -- the control that must not break",
     "namespace n {\nclass plain_thing {\n public:\n  void go();\n};\n}\n",
     "n::plain_thing"),
    ("logkit: export macro before the name",
     "namespace logkit {\nclass LOGKIT_API journal {\n public:\n"
     "  void flush();\n};\n}\n",
     "logkit::journal"),
    ("kvstore: the same shape, an export macro before the name",
     "namespace kvstore {\nclass KVSTORE_EXPORT KV {\n public:\n"
     "  virtual ~KV();\n};\n}\n",
     "kvstore::KV"),
    ("macro WITH AN ARGUMENT",
     'namespace n {\nclass TEXT_VISIBILITY("default") parse_error {\n'
     " public:\n  void what();\n};\n}\n",
     "n::parse_error"),
    ("`final` before the base clause",
     "namespace n {\nclass LOGKIT_API layout_formatter final : "
     "public formatter {\n public:\n  void go();\n};\n}\n",
     "n::layout_formatter"),
    ("QUALIFIED out-of-line nested class",
     "namespace kvstore {\nstruct KVImpl::Batch {\n  int seq;\n};\n}\n",
     "kvstore::KVImpl::Batch"),
    ("base clause split across lines",
     "namespace logkit {\nclass LOGKIT_API queued_journal final : "
     "public std::enable_shared_from_this<queued_journal>,\n"
     "                                      public journal {\n public:\n"
     "  void flush();\n};\n}\n",
     "logkit::queued_journal"),
]


def _names(src):
    return [r["name"] for r in sym.extract_cpp_symbols(src)]


def test_every_extracted_class_name_appears_in_its_own_source():
    """THE ACCEPTANCE CHECK A COUNT CANNOT MAKE. Not "is the count
    right" -- is the NAME the one written in the file.

    REVERT-RED: restore the first-identifier capture (use the regex's own
    group(2) instead of `_cpp_tag_name`) and every macro-bearing case reds
    with the MACRO as the name, which is precisely the defect this guards."""
    for label, src, want in NAME_CASES:
        got = _names(src)
        assert want in got, "%s: wanted %r, got %r" % (label, want, got)
        # and the name must be a token of the source, not an invention
        leaf = want.split("::")[-1]
        assert re.search(r"\b%s\b" % re.escape(leaf), src), label


def test_no_extracted_name_is_an_all_caps_macro():
    """The defect's own signature, stated as a law rather than a list: an
    ALL_CAPS_WITH_UNDERSCORE token is how every library spells an export
    macro, and none of them is a class.

    REVERT-RED: same revert as above -- LOGKIT_API and KVSTORE_EXPORT
    reappear as names."""
    macroish = re.compile(r"^[A-Z][A-Z0-9]*_[A-Z0-9_]*$")
    for label, src, _want in NAME_CASES:
        for name in _names(src):
            for part in name.split("::"):
                assert not macroish.match(part), "%s: %r" % (label, name)


def test_the_members_owner_is_the_class_not_the_macro():
    """How far the macro-as-name defect reaches. The class name also
    names the FRAME, and the frame owns every member -- so a macro taken
    as the class name becomes the owner of every method, on every member
    row of the class.

    REVERT-RED: restore the first-identifier capture in `_classify` alone
    -- the class ROW is then right while every member still reads
    `n::LOGKIT_API::flush`, which is the half a row-only fix would miss."""
    src = ("namespace logkit {\nclass LOGKIT_API journal {\n public:\n"
           "  void flush() { }\n};\n}\n")
    names = _names(src)
    assert "logkit::journal" in names
    assert "logkit::journal::flush" in names, names


def test_a_header_neither_grammar_can_read_is_not_called_c():
    """THE FAILURE DIRECTION. Zero symbols from both grammars must not
    read as no divergence and so as `c`: that would report an extraction
    failure as a language fact, and every grammar gap would arrive
    disguised as one.

    REVERT-RED: delete the zero-from-both branch and this reds with `c`
    for a file that says `namespace` and `template` on its face."""
    cpp_no_symbols = ("namespace n {\ntemplate <typename T>\n"
                      "using Vec = std::vector<T>;\nusing Handle = int;\n}\n")
    assert sym.classify_header_lang(cpp_no_symbols) == "cpp"


def test_a_header_with_no_cpp_construct_still_reads_as_c():
    """The other direction, so the third state is not a one-way ratchet: a
    file showing nothing C++ is still C, and it reaches that answer from
    what it SHOWS rather than from what a reader failed to find."""
    assert sym.classify_header_lang(
        "#ifndef X\n#define X\n#define WIDTH 16\n#endif\n") == "c"


def test_a_comment_mentioning_cpp_does_not_make_a_file_cpp():
    """The constructs are read over the COMMENT-BLANKED view. Without
    that, a C header whose comment says `class` or `std::` would be
    reclassified by its own prose.

    REVERT-RED: read the raw text instead of the blanked view and this
    reds with `cpp`."""
    assert sym.classify_header_lang(
        "/* see class Foo in namespace n, or std::vector */\n"
        "#define WIDTH 16\n") == "c"
