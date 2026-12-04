"""The Design view's inferred records: the dictionary shapes the scan admits as
records are listed under their own head in the index and open as one dashed box,
with the rule that admitted them, their construction sites, and no arrow.

A record is a shape read off how the code builds and reads a dictionary, never a
class the code declares, so it is never counted or drawn as one. These pins read
the page build_data writes for real scans of small invented codebases, through
the same node harness the Design view's own pins use.
"""
import copy
import html
import json
import pathlib
import re

import pytest

from ambitgraph import design_tokens, omniscient_next
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance
from test_next_design_view import (
    NEXT, _attrs, _box_slice, _diagram, _fail_if_unbuilt, _key, _row, _run, _text, _elements)
from test_shell_theme import contrast

# a codebase whose orders are one dictionary shape built in two places and read
# in two functions (admitted), beside a shape built once and read once (never
# admitted), and one declared class
_RECORD_FILES = {
    "shop/__init__.py": "",
    "shop/orders.py": (
        "def new_order(sku, qty):\n"
        '    return {"sku": sku, "qty": qty, "note": ""}\n\n\n'
        "def rush_order(sku):\n"
        '    return {"sku": sku, "qty": 1, "note": "rush"}\n\n\n'
        "def order_total(order, price):\n"
        '    return order["qty"] * price + len(order["note"])\n\n\n'
        "def order_label(order):\n"
        '    return order["sku"] + " x" + str(order.get("qty"))\n\n\n'
        "def settings():\n"
        '    return {"theme": "dark", "size": 3}\n\n\n'
        "def apply(cfg):\n"
        '    return cfg["theme"] + str(cfg["size"])\n'
    ),
    "shop/models.py": (
        "class Basket:\n"
        "    items: list\n"
    ),
}
# Python with no dictionary shape built and read widely enough to be admitted
_NO_RECORD_FILES = {
    "tools/__init__.py": "",
    "tools/calc.py": (
        "class Meter:\n"
        "    reading: int = 0\n\n\n"
        "def add(a, b):\n"
        "    return a + b\n"
    ),
}
# no Python file at all
_NO_PYTHON_FILES = {
    "web/lamp.ts": "export class Lamp {\n  on: boolean;\n}\n",
}
# one file whose orders are a shape built twice and read in two functions, its
# statements spelled by `say` and `close`: Python 2's print statement, which the
# parser refuses, or Python 3's print call, which it reads
_LEGACY_ORDERS = (
    "def new_order(sku):\n"
    "    {say} 'new'{close}\n"
    "    return {{'sku': sku, 'qty': 1}}\n\n\n"
    "def rush(sku):\n"
    "    {say} 'rush'{close}\n"
    "    return {{'sku': sku, 'qty': 2}}\n\n\n"
    "def total(o):\n"
    "    return o['sku'] + o['qty']\n\n\n"
    "def label(o):\n"
    "    return o['sku'] + str(o['qty'])\n"
)
# the orders file as the parser refuses it, and as it reads it
_UNREAD_ORDERS = _LEGACY_ORDERS.format(say="print", close="")
_READ_ORDERS = _LEGACY_ORDERS.format(say="print(", close=")")
# a readable file beside the orders, holding one class and no record
_LEGACY_CALC = "class Meter:\n    reading: int = 0\n"
# the shape the readable orders file is admitted as
LEGACY_SHAPE = "{qty, sku}"
# one feed-item shape built in feeds/a/make.py and in feeds/b/make.py, two files
# sharing a name, and read in two functions: admitted, with its record in
# feeds/a, a folder holding no class; beside one class in app
_FEED_FILES = {
    "feeds/a/make.py": (
        "def one():\n"
        '    return {"url": "a", "title": "first"}\n'
    ),
    "feeds/b/make.py": (
        "def two():\n"
        '    return {"url": "b", "title": "second"}\n\n\n'
        "def show(item):\n"
        '    return item["url"] + item["title"]\n\n\n'
        "def keep(item):\n"
        '    return item.get("url"), item.get("title")\n'
    ),
    "app/models.py": "class Thing:\n    x: int = 0\n",
}
# the feed-item shape's name as the engine spells it
FEED_SHAPE = "{title, url}"
# a folder, pkg, whose files hold one admitted shape and no class, beside its one
# subfolder, pkg/sub, whose file holds one class
_BESIDE_SUBFOLDER_FILES = {
    "pkg/__init__.py": "",
    "pkg/make.py": (
        "def one():\n"
        '    return {"sku": 1, "qty": 2}\n\n\n'
        "def two():\n"
        '    return {"sku": 3, "qty": 4}\n\n\n'
        "def total(order):\n"
        '    return order["sku"] + order["qty"]\n\n\n'
        "def label(order):\n"
        '    return str(order.get("sku")) + str(order.get("qty"))\n'
    ),
    "pkg/sub/__init__.py": "",
    "pkg/sub/models.py": "class Thing:\n    x: int = 0\n",
}
# the shape pkg/make.py is admitted as
BESIDE_SHAPE = "{qty, sku}"
# a ledger entry's key longer than a card is wide
LONG_KEY = "description_of_the_entry_in_full_length_for_the_general_ledger"
# one ledger-entry shape with that key, a number wherever it is built, built
# twice and read in two functions
_LONG_KEY_FILES = {
    "ledger/__init__.py": "",
    "ledger/entries.py": (
        "def opening(amount):\n"
        '    return {"amount": amount, "' + LONG_KEY + '": 1}\n\n\n'
        "def closing(amount):\n"
        '    return {"amount": amount, "' + LONG_KEY + '": 2}\n\n\n'
        "def show(entry):\n"
        '    return entry["amount"] + entry["' + LONG_KEY + '"]\n\n\n'
        "def keep(entry):\n"
        '    return entry.get("amount"), entry.get("' + LONG_KEY + '")\n'
    ),
}
# the font size each class of a card's text rows is drawn at (next_embed.css's
# .oc- rules), the size its width is estimated at
_ROW_SIZES = {"oc-card-title": 12.5, "oc-dec": 10, "oc-field": 11, "oc-method": 11, "oc-dim-text": 10.5,
              "oc-more": 10, "oc-badge": 9.5, "oc-outside": 10, "oc-delta": 10.5}
# a character's advance as a share of its font size: the page's own estimate for
# its monospaced face, the wider of its two faces
_ADVANCE = 0.6
# the gap a field row's type is drawn at after its name (objectcard.js fieldRow's dx)
_TYPE_GAP = 8
# the admitted shape's name as the engine spells it: its keys, sorted, in braces
ORDER_SHAPE = "{note, qty, sku}"
NO_ARROW_SENTENCE = "No arrows: the scan does not measure which classes or functions pass this record."


def _scan(tmp_path_factory, label, files):
    """The real page payload for a real scan of one invented codebase.

    Logic: writes the files into a fresh folder, scans it with the inventory's
      plain folder walk in place of git, and builds the page payload from the run.
    @param tmp_path_factory: pytest's factory of per-session folders (object)
    @param label: the fresh folder's name (str)
    @param files: each file's repository-relative path and text (dict)
    @return: the page payload, with the run folder under "_run" (dict)
    """
    root = tmp_path_factory.mktemp(label)
    repo = root / "repo"
    for relative_path, text in files.items():
        target = repo / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    import ambitgraph.inventory as inventory
    # the walk fallback, so the scan never depends on the host's git state
    saved = inventory._git_files
    inventory._git_files = lambda repo_path: None
    try:
        advance(repo, ScanConfig(), root / "out")
    finally:
        inventory._git_files = saved
    data = omniscient_next.build_data(str(root / "out"))
    data["_run"] = str(root / "out")
    return data


@pytest.fixture(scope="module")
def payload(tmp_path_factory):
    """The payload of the codebase holding one admitted record.

    @param tmp_path_factory: pytest's factory of per-session folders (object)
    @return: the page payload (dict)
    """
    return _scan(tmp_path_factory, "design_records", _RECORD_FILES)


@pytest.fixture(scope="module")
def no_record_payload(tmp_path_factory):
    """The payload of a Python codebase with no admitted record.

    @param tmp_path_factory: pytest's factory of per-session folders (object)
    @return: the page payload (dict)
    """
    return _scan(tmp_path_factory, "design_no_records", _NO_RECORD_FILES)


@pytest.fixture(scope="module")
def no_python_payload(tmp_path_factory):
    """The payload of a codebase with no Python file.

    @param tmp_path_factory: pytest's factory of per-session folders (object)
    @return: the page payload (dict)
    """
    return _scan(tmp_path_factory, "design_no_python", _NO_PYTHON_FILES)


@pytest.fixture(scope="module")
def feed_payload(tmp_path_factory):
    """The payload of the codebase whose one record sits in a folder holding no class.

    @param tmp_path_factory: pytest's factory of per-session folders (object)
    @return: the page payload (dict)
    """
    return _scan(tmp_path_factory, "design_feed_records", _FEED_FILES)


def _feed_record(data):
    """The one admitted feed-item shape, failing naming the fact when the scan did
    not admit it as the fixture intends.

    @param data: the feed codebase's payload (dict)
    @return: the feed-item shape's record row (dict)
    """
    records = _records(data)
    assert [row["name"] for row in records] == [FEED_SHAPE], "premise: {!r}".format(records)
    feed = records[0]
    assert feed["unit"] == "feeds/a/make.py", "premise: {!r}".format(feed)
    assert [site["unit"] for site in feed["constructed_at"]] == ["feeds/a/make.py", "feeds/b/make.py"], (
        "premise: {!r}".format(feed))
    return feed


def _fold_head_words(markup, path):
    """The visible words of the one fold head opening a folder.

    @param markup: the index's markup (str)
    @param path: the folder's full path (str)
    @return: the head's text (str)
    """
    # every fold head of that folder, by where its opening tag ends
    ends = [end for attrs, _start, end in _elements(markup, "cd-fold") if attrs.get("data-cd-dir") == path]
    assert len(ends) == 1, "one head opens {}: {!r}".format(path, ends)
    # the head holds spans only, so its own close is the next </div>
    return _text(markup[ends[0]:markup.index("</div>", ends[0])])


def _records(data):
    """Every record row the scan admitted, across every file.

    @param data: a page payload (dict)
    @return: the record rows (list of dict)
    """
    # each object row of kind record, file by file
    return [row for node in data["nodes"] for row in node.get("objects") or [] if row.get("kind") == "record"]


def _order_record(data):
    """The one admitted order shape, failing naming the fact when the scan did not
    admit exactly that one shape, so no pin passes or fails on a changed premise.

    @param data: the record codebase's payload (dict)
    @return: the order shape's record row (dict)
    """
    records = _records(data)
    assert [row["name"] for row in records] == [ORDER_SHAPE], "premise: {!r}".format(records)
    order = records[0]
    assert order["built"] == 2 and order["read_at"] == 2, "premise: {!r}".format(order)
    assert len(order["constructed_at"]) == 2, "premise: {!r}".format(order)
    return order


def _shop_index(data):
    """The index with the shop folder opened by its own head, as a reader opens it.

    @param data: the record codebase's payload (dict)
    @return: the pane's markup (str)
    """
    result = _run(data, 'clickOn("cdfold|shop"); out.html = container.innerHTML;')
    _fail_if_unbuilt(result)
    return result["html"]


def _record_page(data, row):
    """One record's own page, opened by the identity the scan gave it.

    @param data: a page payload (dict)
    @param row: the record's row (dict)
    @return: the page's markup (str)
    """
    result = _diagram(data, row)
    _fail_if_unbuilt(result)
    assert result["ok"], "openClass refused the record {}".format(_key(row))
    return result["html"]


# ===========================================================================
# the index
# ===========================================================================

def test_each_admitted_record_is_listed_once_under_inferred_records_never_among_the_classes(payload):
    """The order shape is listed once, under "Inferred records · 1" in its own
    folder, and the folder's class count and class rows leave it out.

    @param payload: the record codebase's payload (dict)
    """
    order = _order_record(payload)
    markup = _shop_index(payload)
    words = _text(markup)
    assert "Inferred records · 1" in words, words
    assert words.count(ORDER_SHAPE) == 1, "the record is listed exactly once: {!r}".format(words)
    # the shop folder's head: the classes beneath it, which a record never joins
    heads = [attrs for attrs, _start, _end in _elements(markup, "cd-fold") if attrs.get("data-cd-dir") == "shop"]
    assert [head.get("data-cd-count") for head in heads] == ["1"], heads
    # every row that opens a class, by its opening handle
    class_rows = [attrs for attrs, _start, _end in _elements(markup, "cd-row")
                  if attrs.get("data-lb", "").startswith("cdopen|")]
    assert len(class_rows) == 1, "only Basket is a class row: {!r}".format(class_rows)


def test_a_dictionary_built_once_and_read_in_one_function_is_never_listed(payload):
    """The settings shape is built once and read in one function, so the scan
    does not admit it and the index never lists it; the control is the order
    shape, which the same index lists, so the reader is seen to find a record
    where one is listed.

    @param payload: the record codebase's payload (dict)
    """
    _order_record(payload)
    words = _text(_shop_index(payload))
    assert ORDER_SHAPE in words, "control: the admitted order shape is listed: {!r}".format(words)
    for key in ("theme", "size"):
        assert key not in words, "an unadmitted shape is never listed: {!r}".format(words)


def test_a_python_codebase_with_no_admitted_record_says_so_once(no_record_payload):
    """A Python codebase whose scan admitted no record says so once on the index.

    @param no_record_payload: the payload of a Python codebase with no admitted record (dict)
    """
    assert _records(no_record_payload) == [], "premise: no record is admitted"
    result = _run(no_record_payload, "cd.home(); out.html = container.innerHTML;")
    _fail_if_unbuilt(result)
    words = _text(result["html"])
    assert words.count("No inferred records") == 1, words


def test_a_run_that_states_no_admission_rule_never_says_it_has_no_records(no_record_payload):
    """A run whose object schema carries no admission rule -- an older
    artifact, or none at all -- never measured which shapes are records, so
    the index never says it has none; the control is the same codebase with
    the rule, whose index says so once.

    @param no_record_payload: the payload of a Python codebase with no admitted record (dict)
    """
    assert "record_admission" in no_record_payload, "premise: the run states its admission rule"
    control = _run(no_record_payload, "cd.home(); out.html = container.innerHTML;")
    _fail_if_unbuilt(control)
    assert _text(control["html"]).count("No inferred records") == 1, "control: {!r}".format(control)
    unstated = copy.deepcopy(no_record_payload)
    del unstated["record_admission"]
    result = _run(unstated, "cd.home(); out.html = container.innerHTML;")
    _fail_if_unbuilt(result)
    words = _text(result["html"])
    assert "No inferred records" not in words, (
        "a run that states no admission rule never claims it has no records: {!r}".format(words))


def test_a_codebase_with_no_python_file_says_records_are_inferred_for_python_only(no_python_payload):
    """A codebase with no Python file says once that records are inferred for
    Python only, and never that it has none.

    @param no_python_payload: the payload of a codebase with no Python file (dict)
    """
    assert not any(node.get("lang") == "py" for node in no_python_payload["nodes"]), "premise"
    result = _run(no_python_payload, "cd.home(); out.html = container.innerHTML;")
    _fail_if_unbuilt(result)
    words = _text(result["html"])
    assert words.count("Records are inferred for Python only") == 1, words
    assert "No inferred records" not in words, words


def test_a_fold_head_over_a_folder_listing_only_records_says_what_it_counts(feed_payload):
    """feeds/a holds the feed-item record and no class, so its head never shows a
    lone 0 that reads as an empty folder: it counts the classes and the records
    beneath it in words. The control is app's head, holding one class and no
    record, which keeps its bare class count.

    @param feed_payload: the feed codebase's payload (dict)
    """
    _feed_record(feed_payload)
    result = _run(feed_payload, "cd.home(); out.html = container.innerHTML;")
    _fail_if_unbuilt(result)
    markup = result["html"]
    assert _fold_head_words(markup, "app") == "▸ app 1", "control: {!r}".format(_fold_head_words(markup, "app"))
    feeds = _fold_head_words(markup, "feeds/a")
    assert feeds == "▸ feeds/a 0 classes · 1 record", (
        "a records-only folder's head says what it counts: {!r}".format(feeds))


def test_a_folder_holding_only_a_record_beside_one_subfolder_keeps_its_head_and_lists_it_once(
        tmp_path_factory):
    """pkg holds the admitted shape and no class, beside pkg/sub, its one
    subfolder, which holds a class. A folder with no class of its own and one
    subfolder reads as one head with that subfolder, but a folder holding a
    record is never merged away: pkg keeps its own head, pkg/sub is its own head
    inside it, and the record is listed once, under pkg's "Inferred records".

    @param tmp_path_factory: pytest's factory of per-session folders (object)
    """
    data = _scan(tmp_path_factory, "design_record_beside_subfolder", _BESIDE_SUBFOLDER_FILES)
    assert [(row["name"], row["unit"]) for row in _records(data)] == [(BESIDE_SHAPE, "pkg/make.py")], (
        "premise: {!r}".format(_records(data)))
    folded = _run(data, "cd.home(); out.html = container.innerHTML;")
    _fail_if_unbuilt(folded)
    # the folders the folded index shows a head for, by their full paths
    root_heads = [attrs.get("data-cd-dir") for attrs, _start, _end in _elements(folded["html"], "cd-fold")]
    assert root_heads == ["pkg"], "pkg keeps its own head, never merged into pkg/sub: {!r}".format(root_heads)
    opened = _run(data, 'clickOn("cdfold|pkg"); clickOn("cdfold|pkg/sub"); out.html = container.innerHTML;')
    _fail_if_unbuilt(opened)
    markup = opened["html"]
    heads = [attrs.get("data-cd-dir") for attrs, _start, _end in _elements(markup, "cd-fold")]
    assert heads == ["pkg", "pkg/sub"], heads
    words = _text(markup)
    assert words.count(BESIDE_SHAPE) == 1, "the record is listed exactly once: {!r}".format(words)
    assert "Inferred records · 1" in words, words
    # every row opening a record, by its opening handle, with the level it is listed at
    record_levels = [attrs.get("data-cd-dir") for attrs, _start, _end in _elements(markup, "cd-row")
                     if attrs.get("data-lb", "").startswith("cdrecord|")]
    assert record_levels == ["pkg"], "the record is listed at pkg's own level: {!r}".format(record_levels)


def test_construction_sites_in_same_named_files_show_their_folders(feed_payload, payload):
    """The feed-item shape is built in feeds/a/make.py and feeds/b/make.py, two
    files of one name, so each site shows its folder and the two never read
    alike. The control is the order shape, built twice in shop/orders.py, whose
    sites keep the file's own name.

    @param feed_payload: the feed codebase's payload (dict)
    @param payload: the record codebase's payload (dict)
    """
    feed = _feed_record(feed_payload)
    markup = _record_page(feed_payload, feed)
    sites = [_text(markup[end:markup.index("</span>", end)]) for _attrs, _start, end in _elements(markup, "cd-site")]
    assert sites == ["feeds/a/make.py · line 2", "feeds/b/make.py · line 2"], sites
    order = _order_record(payload)
    order_markup = _record_page(payload, order)
    order_sites = [_text(order_markup[end:order_markup.index("</span>", end)])
                   for _attrs, _start, end in _elements(order_markup, "cd-site")]
    assert order_sites == ["orders.py · line %d" % site["line"] for site in order["constructed_at"]], order_sites


def test_the_index_counts_one_class_in_the_singular(payload, no_python_payload):
    """One quiet class and one TypeScript class each read in the singular:
    Basket is the record codebase's one class with no recorded relation, and
    Lamp the codebase with no Python file's one TypeScript class. The plural
    forms are pinned with their counts of five and two in the Design view's own
    pins.

    @param payload: the record codebase's payload (dict)
    @param no_python_payload: the payload of a codebase with no Python file (dict)
    """
    words = _index_words(payload)
    assert ("1 has no recorded inheritance or holds with another scanned class — measured by the "
            "scan, not assumed.") in words, words
    lamp_words = _index_words(no_python_payload)
    assert ("1 TypeScript and JavaScript class is not counted among them: its inheritance is not "
            "resolved yet.") in lamp_words, lamp_words


def _index_words(data):
    """The index's visible words, the folders left folded.

    @param data: a page payload (dict)
    @return: the index's text (str)
    """
    result = _run(data, "cd.home(); out.html = container.innerHTML;")
    _fail_if_unbuilt(result)
    return _text(result["html"])


def test_the_index_never_says_it_has_no_records_over_python_the_scan_could_not_read(tmp_path_factory):
    """legacy/orders.py is Python 2, which the parser refuses, beside a readable
    legacy/calc.py: the scan never read the file that builds the orders, so the
    index never says there are no inferred records; it says how many Python
    files the scan could not read and that records in them are not known. The
    control is the same file in Python 3 spelling, which the scan reads and
    admits the orders shape from, with no word of an unread file.

    @param tmp_path_factory: pytest's factory of per-session folders (object)
    """
    unread = _scan(tmp_path_factory, "design_unread_orders", {
        "legacy/__init__.py": "", "legacy/orders.py": _UNREAD_ORDERS, "legacy/calc.py": _LEGACY_CALC})
    read = _scan(tmp_path_factory, "design_read_orders", {
        "legacy/__init__.py": "", "legacy/orders.py": _READ_ORDERS, "legacy/calc.py": _LEGACY_CALC})
    assert [row["name"] for row in _records(read)] == [LEGACY_SHAPE], "control premise: the read file holds a record"
    assert _records(unread) == [] and "record_admission" in unread, "premise: nothing admitted, the rule stated"
    assert unread.get("unread_python_files") == 1 and read.get("unread_python_files") == 0, (
        "the page data carries how many Python files the scan could not read: {!r} {!r}".format(
            unread.get("unread_python_files"), read.get("unread_python_files")))
    words = _index_words(unread)
    assert "No inferred records: no dictionary shape" not in words, words
    assert "1 Python file could not be read, so records in it are not known" in words, words
    read_words = _index_words(read)
    assert "could not be read" not in read_words, read_words
    opened = _run(read, 'clickOn("cdfold|legacy"); out.html = container.innerHTML;')
    _fail_if_unbuilt(opened)
    assert LEGACY_SHAPE in _text(opened["html"]), "control: the read file's record is listed"


def test_the_index_never_says_it_has_no_classes_over_python_the_scan_could_not_read(tmp_path_factory):
    """A codebase whose one Python file the parser refuses holds no class the
    scan read, but the scan never read that file: the index says how many
    Python files it could not read and that classes in them are not known,
    never that the codebase has no class. The control is the same file in
    Python 3 spelling, read and holding no class, whose index says so plainly.

    @param tmp_path_factory: pytest's factory of per-session folders (object)
    """
    unread = _scan(tmp_path_factory, "design_lone_unread", {"legacy/orders.py": _UNREAD_ORDERS})
    read = _scan(tmp_path_factory, "design_lone_read", {"legacy/orders.py": _READ_ORDERS})
    words = _index_words(unread)
    assert "The scan recorded no class, interface or type in this codebase." not in words, words
    assert "1 Python file could not be read, so any classes in it are not known" in words, words
    read_words = _index_words(read)
    assert "The scan recorded no class, interface or type in this codebase." in read_words, read_words
    assert "could not be read" not in read_words, read_words


def _index_heading(data):
    """The index's heading, the line above its introduction.

    @param data: a page payload (dict)
    @return: the heading's visible words (str)
    """
    result = _run(data, "cd.home(); out.html = container.innerHTML;")
    _fail_if_unbuilt(result)
    # the one heading div of the index page
    match = re.search(r'<div class="cd-h1">(.*?)</div>', result["html"], re.S)
    assert match, "the index draws its heading: {!r}".format(result["html"][:400])
    return _text(match.group(1))


def test_the_empty_index_heading_never_says_no_classes_bare_over_python_the_scan_could_not_read(
        tmp_path_factory):
    """Over a lone Python file the parser refuses, the index's heading never
    reads a bare "No classes": the scan never read the file, so the heading
    says the files it read hold none. The control is the same file in Python 3
    spelling, read and holding no class, whose heading keeps "No classes".

    @param tmp_path_factory: pytest's factory of per-session folders (object)
    """
    unread = _scan(tmp_path_factory, "design_lone_unread_heading", {"legacy/orders.py": _UNREAD_ORDERS})
    read = _scan(tmp_path_factory, "design_lone_read_heading", {"legacy/orders.py": _READ_ORDERS})
    assert unread.get("unread_python_files") == 1, "premise: the file is unread"
    heading = _index_heading(unread)
    assert heading != "No classes", "a bare 'No classes' over an unread Python file: {!r}".format(heading)
    assert heading == "No classes in the files the scan read", heading
    assert _index_heading(read) == "No classes", "control: a read codebase with no class keeps main's heading"


def _no_tie_sentences(data, row):
    """The sentence saying a class has no recorded tie, as the index and as one
    class's own page print it.

    @param data: a page payload (dict)
    @param row: the class whose page is opened (dict)
    @return: {"the index": its sentence, "<name>'s page": its sentence}, each
      "" where that page prints none (dict)
    """
    index = _run(data, "cd.home(); out.html = container.innerHTML;")
    _fail_if_unbuilt(index)
    page = _diagram(data, row)
    _fail_if_unbuilt(page)
    assert page["ok"], "openClass refused {}".format(_key(row))
    found = {}
    for where, markup in (("the index", index["html"]), (row["name"] + "'s page", page["html"])):
        # each note's visible words, the one about a class with no recorded tie kept
        notes = [_text(note) for note in re.findall(r'<div class="cd-note">(.*?)</div>', markup, re.S)]
        found[where] = " ".join(note for note in notes if "no recorded inheritance or holds" in note)
    return found


# legacy/calc.py's Meter, read by the scan, and legacy/orders.py's Order built on
# it, spelled by `say`: Python 2's print statement, which the parser refuses, or
# Python 3's print call, which it reads
_METER_CALC = "class Meter:\n    reading: int = 0\n\n    def read(self):\n        return self.reading\n"
_METER_ORDERS = (
    "from legacy.calc import Meter\n\n\n"
    "class Order(Meter):\n"
    "    def read(self):\n"
    "        {say}\n"
    "        return 1\n")


def test_a_class_with_no_recorded_tie_is_never_called_measured_over_python_the_scan_could_not_read(
        tmp_path_factory):
    """legacy/orders.py, which the parser refuses, declares Order built on
    legacy/calc.py's Meter. Meter has no tie the scan recorded, but a tie
    through the unread file is not known: the index's sentence and Meter's own
    page say how many Python files could not be read and never call the
    absence "measured by the scan, not assumed". The control is the same pair
    read, where Order is built on Meter and neither sentence is said at all.

    @param tmp_path_factory: pytest's factory of per-session folders (object)
    """
    files = {"legacy/__init__.py": "", "legacy/calc.py": _METER_CALC}
    unread = _scan(tmp_path_factory, "design_unread_subclass",
                   dict(files, **{"legacy/orders.py": _METER_ORDERS.format(say="print 'x'")}))
    read = _scan(tmp_path_factory, "design_read_subclass",
                 dict(files, **{"legacy/orders.py": _METER_ORDERS.format(say="print('x')")}))
    assert unread.get("unread_python_files") == 1, "premise: orders.py is unread"
    meter = _row(unread, "legacy/calc.py", "Meter")
    assert not meter.get("subclasses") and not meter.get("bases_resolved"), "premise: {!r}".format(meter)
    sentences = _no_tie_sentences(unread, meter)
    for where, sentence in sentences.items():
        assert sentence, "premise: {} says Meter has no recorded tie".format(where)
        assert "measured by the scan, not assumed" not in sentence, (
            "{} calls an absence measured over an unread Python file: {!r}".format(where, sentence))
        assert "1 Python file could not be read" in sentence, (
            "{} names the Python files the scan could not read: {!r}".format(where, sentence))
    assert [base["name"] for base in _row(read, "legacy/orders.py", "Order")["bases_resolved"]] == ["Meter"], (
        "control premise: read, Order is built on Meter")
    for where, sentence in _no_tie_sentences(read, _row(read, "legacy/calc.py", "Meter")).items():
        assert sentence == "", (
            "control: {} never says Meter has no tie once Order is read: {!r}".format(where, sentence))


# ===========================================================================
# the record's own page
# ===========================================================================

def test_a_record_opens_into_one_dashed_box_whose_legend_says_it_was_inferred(payload):
    """The order shape's page draws one box, the dashed record card, and its key
    says in words that the shape was inferred, never declared.

    @param payload: the record codebase's payload (dict)
    """
    order = _order_record(payload)
    markup = _record_page(payload, order)
    boxes = _elements(markup, "cd-box", tag="g")
    assert len(boxes) == 1, "a record page draws one box: {!r}".format(boxes)
    attrs = boxes[0][0]
    assert attrs.get("data-cd-key") == _key(order), attrs
    assert "oc-record" in attrs.get("class", "").split(), "the box is the dashed record card: {!r}".format(attrs)
    assert ("dashed: a shape the code builds and reads without declaring a class — inferred, never declared"
            in _text(markup)), _text(markup)


# the words the record page states its admission rule in, filled from the run's own numbers
_PLAIN_RULE = ("Admitted by the run's own rule: a dictionary literal whose every key is a plain string, "
               "with at least {min_keys} keys, read by at least {min_reads} distinct functions that each "
               "read at least {keys_for_a_read} of its keys, and either built in at least {min_builds} "
               "places or read by at least {read_widely} such functions.")
_PLAIN_BOUND = ("The count of functions reading it is an upper bound: without type inference, two shapes "
                "that share {keys_for_a_read} keys can each collect the other's readers.")
# what the rule's data spells and a stranger cannot read: its field names, its keys and its operators
_DATA_SPELLINGS = ("read_at", ">=", "min_keys", "min_reads", "min_builds", "read_widely", "keys_for_a_read",
                   "built is", "dict literal")


def test_the_record_page_states_the_admission_rule_in_plain_words_from_the_runs_own_numbers(payload):
    """The page says the rule that admitted the shape in plain words built from
    the numbers the run carries, and the upper bound on its reader count, with
    no data key and no operator reaching the reader. A copy of the run with
    other numbers is said with those numbers, so the words follow the data.

    @param payload: the record codebase's payload (dict)
    """
    order = _order_record(payload)
    thresholds = payload["record_admission"]["thresholds"]
    assert thresholds == {"min_keys": 2, "min_reads": 2, "min_builds": 2, "read_widely": 3,
                          "keys_for_a_read": 2}, "premise: {!r}".format(thresholds)
    words = _text(_record_page(payload, order))
    assert _PLAIN_RULE.format(**thresholds) in words, words
    assert _PLAIN_BOUND.format(**thresholds) in words, words
    for spelling in _DATA_SPELLINGS:
        assert spelling not in words, "the page never prints {!r}: {!r}".format(spelling, words)
    other = copy.deepcopy(payload)
    other["record_admission"]["thresholds"] = {"min_keys": 4, "min_reads": 5, "min_builds": 6,
                                               "read_widely": 7, "keys_for_a_read": 3}
    other_words = _text(_record_page(other, _order_record(other)))
    assert _PLAIN_RULE.format(**other["record_admission"]["thresholds"]) in other_words, other_words
    assert _PLAIN_BOUND.format(**other["record_admission"]["thresholds"]) in other_words, other_words


def test_a_record_page_whose_run_gives_no_numbers_for_its_rule_never_prints_the_rules_data(payload):
    """A run that states its rule only as the data's own text -- an older
    artifact, with no thresholds -- is not restated: the page says the run gives
    no numbers for the rule and prints none of the rule's keys or operators. A
    run with no rule at all says the rule is not stated.

    @param payload: the record codebase's payload (dict)
    """
    textual = copy.deepcopy(payload)
    # the rule's numbers taken out, as a run written before they travelled carries none
    textual["record_admission"].pop("thresholds", None)
    assert ">=" in textual["record_admission"]["rule"], "premise: the rule's own text carries its operators"
    words = _text(_record_page(textual, _order_record(textual)))
    assert "This run does not give the numbers of the rule that admitted this shape." in words, words
    for spelling in _DATA_SPELLINGS:
        assert spelling not in words, "the page never prints {!r}: {!r}".format(spelling, words)
    unstated = copy.deepcopy(payload)
    del unstated["record_admission"]
    unstated_words = _text(_record_page(unstated, _order_record(unstated)))
    assert "The rule that admitted this shape is not stated in this run." in unstated_words, unstated_words
    assert "upper bound:" not in unstated_words, unstated_words


def test_every_construction_site_of_a_record_links_to_its_file(payload):
    """Each place that builds the shape is listed with its line, as a link that
    opens its file.

    @param payload: the record codebase's payload (dict)
    """
    order = _order_record(payload)
    markup = _record_page(payload, order)
    # every element opening a construction site's file, by its handle
    links = [attrs.get("data-lb") for attrs, _start, _end in _elements(markup, "cd-site")]
    assert links == ["cdsite|" + site["unit"] for site in order["constructed_at"]], links
    words = _text(markup)
    for site in order["constructed_at"]:
        assert "orders.py · line %d" % site["line"] in words, (site, words)


def test_clicking_or_pressing_enter_on_a_construction_site_opens_the_library_at_its_file(feed_payload):
    """Each construction site on the feed-item shape's page is a control: a
    click on it, and Enter pressed on it, hand its own file to the Library --
    feeds/a/make.py for the first site, feeds/b/make.py for the second.

    @param feed_payload: the feed codebase's payload (dict)
    """
    feed = _feed_record(feed_payload)
    markup = _record_page(feed_payload, feed)
    # each site control's handle, read off the page the reader sees
    handles = [attrs.get("data-lb") for attrs, _start, _end in _elements(markup, "cd-site")]
    assert handles == ["cdsite|feeds/a/make.py", "cdsite|feeds/b/make.py"], "premise: {!r}".format(handles)
    # the record's page opened, then every site clicked, then every site pressed with Enter,
    # each run of them recording the files the Library was asked to open
    body = ("var opened = []; cd.onOpenLibrary = function (id) { opened.push(id); };"
            "cd.openClass(%s, %d, %s);"
            "%s.forEach(function (handle) { clickOn(handle); }); out.clicked = opened.slice();"
            "opened.length = 0;"
            '%s.forEach(function (handle) { keyOn("Enter", handle); }); out.entered = opened.slice();'
            ) % (json.dumps(feed["unit"]), feed["def_line"], json.dumps(feed["name"]),
                 json.dumps(handles), json.dumps(handles))
    result = _run(feed_payload, body)
    _fail_if_unbuilt(result)
    files = [site["unit"] for site in feed["constructed_at"]]
    assert result["clicked"] == files, "a click on each site opens its own file: {!r}".format(result)
    assert result["entered"] == files, "Enter on each site opens its own file: {!r}".format(result)


def _rows_past_the_card(box):
    """Every text row of one drawn card that runs past the card's inner right
    edge, and every row drawn with no text at all.

    Logic: the card's border is its first <rect>; a row's width is estimated
      from its class's font size at the page's monospaced advance, the wider of
      its two faces, so an estimate that fits is a drawing that fits; a field
      row is its name's tspan, the gap, then its type's; a title's rows are its
      tspans, each on its own line.
    @param box: one card's own markup, from its <g> to its close (str)
    @return: each offending row's classes and text (list of tuple)
    """
    rect = _attrs(re.search(r"<rect\b[^>]*>", box).group(0))
    # the card's right edge less the margin its rows are drawn in from the left
    inner_right = float(rect["x"]) + float(rect["width"]) - 10
    found = []
    for match in re.finditer(r"(<text\b[^>]*>)(.*?)</text>", box, re.S):
        attrs = _attrs(match.group(1))
        classes = attrs.get("class", "").split()
        size = max([_ROW_SIZES.get(name, 0) for name in classes] or [0]) or 11
        # each tspan's classes and decoded text, in drawing order
        spans = [(_attrs(tag).get("class", ""), html.unescape(text))
                 for tag, text in re.findall(r"(<tspan\b[^>]*>)([^<]*)</tspan>", match.group(2))]
        if "oc-card-title" in classes:
            widths = [len(text) * size * _ADVANCE for _cls, text in spans]
        elif spans:
            # the name at the row's size, then the type at its own class's size after the gap
            widths = [len(spans[0][1]) * size * _ADVANCE + sum(
                _TYPE_GAP + len(text) * _ROW_SIZES.get(cls, size) * _ADVANCE for cls, text in spans[1:] if text)]
        else:
            text = html.unescape(match.group(2))
            if not text.strip():
                found.append((classes, "an empty row"))
            widths = [len(text) * size * _ADVANCE]
        if float(attrs["x"]) + max(widths) > inner_right + 0.5:
            found.append((classes, _text(match.group(2))))
    return found


def test_a_records_long_key_is_drawn_whole_inside_its_card(tmp_path_factory):
    """A ledger entry's key is longer than the record card is wide: on the
    record's own page the key and its kind are drawn whole, every row inside the
    card's border, so nothing reaches the canvas edge and is cut there.

    @param tmp_path_factory: pytest's factory of per-session folders (object)
    """
    data = _scan(tmp_path_factory, "design_long_key_record", _LONG_KEY_FILES)
    records = _records(data)
    assert len(records) == 1, "premise: {!r}".format(records)
    entry = records[0]
    kinds = {field["name"]: field.get("seen_as") for field in entry["fields"]}
    assert kinds.get(LONG_KEY) == "number", "premise: the long key is a number wherever built: {!r}".format(kinds)
    box = _box_slice(_record_page(data, entry), _key(entry))
    past = _rows_past_the_card(box)
    assert past == [], "every row stays inside the card: {!r}".format(past)
    # the box's drawn text, with nothing put between its rows, holds the key whole
    drawn = "".join(html.unescape(text) for text in re.findall(r">([^<]*)<", box))
    assert LONG_KEY in drawn, "the whole key is drawn: {!r}".format(drawn)
    assert "number" in _text(box), "the key's kind is drawn: {!r}".format(_text(box))


def test_a_record_cards_dashed_outline_reaches_three_to_one_against_the_card_in_both_themes():
    """The dashed outline is the one mark that sets a record apart from a class,
    so it must be seen: the stroke a record card's border is drawn in, read from
    the stylesheet's own rules, against the card's fill, both resolved through
    the embed's own tokens, reaches a contrast of at least 3:1 in the dark and
    the light theme.
    """
    # the stylesheet with its comments dropped, so a rule written inside one is never read
    css = re.sub(r"/\*.*?\*/", "", (pathlib.Path(NEXT) / "next_embed.css").read_text(encoding="utf-8"), flags=re.S)

    def declared(selector, prop):
        """The token one rule sets a property to, or None where it sets none.

        @param selector: the rule's selector, exactly as the stylesheet writes it (str)
        @param prop: the property's name (str)
        @return: the token's name without its dashes, or None (str or None)
        """
        rule = re.search(r"(?:^|\})\s*" + re.escape(selector) + r"\s*\{([^}]*)\}", css)
        assert rule, "the stylesheet carries a {} rule".format(selector)
        value = re.search(r"(?:^|;)\s*" + prop + r"\s*:\s*var\(--([\w-]+)\)", rule.group(1))
        return value.group(1) if value else None

    # the record's own stroke where it declares one, else the card's, which it inherits
    stroke = declared(".oc-card.oc-record rect", "stroke") or declared(".oc-card rect", "stroke")
    fill = declared(".oc-card rect", "fill")
    for theme, tokens in (("dark", design_tokens.NEXT_EMBED), ("light", design_tokens.NEXT_EMBED_LIGHT)):
        ratio = contrast(tokens[stroke], tokens[fill])
        assert ratio >= 3, "{}: the record outline --{} on the card's --{} is {:.2f}:1".format(
            theme, stroke, fill, ratio)


def test_a_record_page_draws_no_arrow_and_says_why(payload):
    """No relation between a record and a class or a function is measured, so
    the page draws no arrow and says so in one sentence.

    @param payload: the record codebase's payload (dict)
    """
    order = _order_record(payload)
    markup = _record_page(payload, order)
    assert not _elements(markup, "cd-edge"), "a record page draws no arrow"
    assert _text(markup).count(NO_ARROW_SENTENCE) == 1, _text(markup)


def _stripped(payload, keys):
    """A copy of the record payload whose order record carries none of the given keys.

    @param payload: the record codebase's payload (dict)
    @param keys: the record row's keys to take out (tuple of str)
    @return: the copy, and its stripped order row (tuple)
    """
    stripped = copy.deepcopy(payload)
    # the one record row of the copy, by its shape's name
    order = [row for row in _records(stripped) if row["name"] == ORDER_SHAPE][0]
    for key in keys:
        del order[key]
    return stripped, order


def test_a_record_row_without_its_counts_or_sites_says_they_are_not_recorded(payload):
    """A record row from an older or malformed artifact may carry no built,
    read_at or constructed_at: the index row, the record page and its card then
    say the counts and the building places are not recorded, never a measured
    x0 and never an empty "built at". A row missing only read_at keeps its built
    count and says the read count is not recorded. The control is the untouched
    row, whose counts are printed.

    @param payload: the record codebase's payload (dict)
    """
    order = _order_record(payload)
    assert "built ×2 · read ×2 at most" in _text(_shop_index(payload)), "control: the counts are printed"
    bare, bare_order = _stripped(payload, ("built", "read_at", "constructed_at"))
    for words in (_text(_shop_index(bare)), _text(_record_page(bare, bare_order))):
        assert "×0" not in words, "an absent count is never a measured zero: {!r}".format(words)
        assert "built and read counts not recorded" in words, words
    page_words = _text(_record_page(bare, bare_order))
    assert "built at" not in page_words, "no empty list of building places: {!r}".format(page_words)
    assert "the places that build it are not recorded" in page_words, page_words
    partial, partial_order = _stripped(payload, ("read_at",))
    words = _text(_shop_index(partial))
    assert "built ×2 · read count not recorded" in words and "read ×0" not in words, words
    assert order["constructed_at"], "premise: the untouched row carries its sites"


def test_read_at_is_labelled_an_upper_bound_wherever_it_is_printed(payload):
    """The count of functions reading the shape is an upper bound, and every place
    that prints it says so beside the number: the index row, the record page, and
    the record card itself, as the Inside view asks for it (capped, no option).

    @param payload: the record codebase's payload (dict)
    """
    order = _order_record(payload)
    # the record card exactly as the Inside view measures and draws it
    probe = "out.card = ObjectCard.draw(ObjectCard.measure(%s, 300, true), {x: 0, y: 0});" % json.dumps(order)
    card = _run(payload, probe)
    _fail_if_unbuilt(card)
    for markup in (_shop_index(payload), _record_page(payload, order), card["card"]):
        words = _text(markup)
        assert "read ×2 at most" in words, words
        assert "read ×2 " not in words.replace("read ×2 at most", ""), (
            "read_at is never printed without its bound: {!r}".format(words))
