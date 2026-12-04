"""Pins for the engine's text-capture seam.

Each test is named for the sentence of the seam contract it proves -- the
fixed set of guarantees the capture, the reader and the page owe each other
-- and its docstring states that guarantee.

Every pin drives the REAL scan. It writes a small repository from the literals
in this file, runs `pipeline.advance(..., deterministic=True)` and reads what
the scan wrote. Nothing here builds a capture artifact by hand: a capture
written by a test agrees with the test and proves nothing about the producer.

Three rules this file keeps:

  1. NOTHING SKIPS. A skipped pin reads as "not failing" and a missing feature
     reads as a pass, so every absence is a failure with a named reason.

  2. THE HARNESS PROVES ITSELF FIRST. Before any capture is read, the scan's
     own inventory and symbols artifacts must exist, so a broken harness never
     prints the same red as an absent feature.

  3. EVERY ABSENCE CHECK CARRIES A PRESENCE WITNESS. A pin that asserts
     something is missing first asserts that what it scans exists.

The switch is set as an attribute on a default ScanConfig rather than through
the constructor, so the real scan runs whether or not the field is declared;
test_the_capture_switch_is_off_by_default_and_outside_every_reuse_key is the
pin that asserts the field itself.
"""
import builtins
import collections
import dataclasses
import hashlib
import json
import os
import pathlib
import shutil
import types

import pytest

from ambit_map.langmirror import MAPLLM_EXTRA_INCLUDE_EXT
from ambitgraph import codelib, explain, explain_stage, langs, pipeline, symbols
from ambitgraph.config import ScanConfig
from ambitgraph.omniscient_next import build_data
from ambitgraph.omniscient_next.standalone import standalone_page

import _samples  # tests/_samples.py


#: The excerpt bounds the contract fixes in advance. Fixtures are sized
#: from these, and
#: test_the_excerpt_stays_inside_the_recorded_bounds_and_names_what_cut_it
#: asserts the artifact records exactly these.
CONTRACT_BOUNDS = {"lines": 200, "chars": 8000}

#: The twelve extensions the description reader covered before the seam; the
#: retirement proof
#: (test_the_unified_reader_reproduces_every_recorded_description_byte_for_byte)
#: and the newly covered population are stated against this set.
COVERED_BEFORE_THE_SEAM = (".jsp", ".jspf", ".java", ".js", ".mjs", ".cjs",
                           ".jsx", ".ts", ".tsx", ".py", ".sh", ".sql")

CAPTURE_PATH = pathlib.Path("results") / "text_capture.json"

#: the description corpus, its page samples under their page names
CORPUS = _samples.family("desc_corpus")

#: the UTF-8 byte order mark, and the corpus sample whose recorded bytes start with it. The sample is stored
#: without the mark, since a tool that reads the repository as source may refuse a file led by one, and a test that
#: reads it writes the marked file first, so the reader is still handed a file that really starts with the mark.
BOM = b"\xef\xbb\xbf"
BOM_LED = "bom_led/sample.py"


def _bom_led_file(folder, stored):
    """Write the BOM-led corpus sample, its mark restored, into folder and return its path.

    @param folder: a folder of the test's own (pathlib.Path)
    @param stored: the sample's bytes as the fixtures folder stores them, with no mark (bytes)
    @return: the written file, whose bytes are the mark followed by the stored bytes (pathlib.Path)
    """
    marked = folder / BOM_LED
    marked.parent.mkdir(parents=True, exist_ok=True)
    marked.write_bytes(BOM + stored)
    return marked


# ---------------------------------------------------------------------------
# Documented fixtures: one file per extension, with the words a reader must
# recover from it.
# ---------------------------------------------------------------------------

#: One documented file per extension covered before the seam, in each
#: language's own header form: extension -> (path, text, expected words).
DOCUMENTED_BEFORE = {
    ".jsp": ("web/orders.jsp", "<%-- Shows the order list. --%>\n<html></html>\n",
             "Shows the order list."),
    ".jspf": ("web/footer.jspf", "<%-- Renders the page footer. --%>\n<p>f</p>\n",
              "Renders the page footer."),
    ".java": ("src/Ledger.java",
              "/** Keeps the running ledger. */\npublic class Ledger {}\n",
              "Keeps the running ledger."),
    ".js": ("web/app.js", "// Starts the browser app.\nconst a = 1;\n",
            "Starts the browser app."),
    ".mjs": ("web/boot.mjs", "// Boots the module graph.\nexport const b = 1;\n",
             "Boots the module graph."),
    ".cjs": ("web/conf.cjs", "// Loads the build settings.\nmodule.exports = {};\n",
             "Loads the build settings."),
    ".jsx": ("web/Card.jsx", "// Draws one order card.\nexport const Card = 1;\n",
             "Draws one order card."),
    ".ts": ("web/total.ts", "// Sums the basket lines.\nexport const t = 1;\n",
            "Sums the basket lines."),
    ".tsx": ("web/Basket.tsx", "// Lists the basket items.\nexport const B = 1;\n",
             "Lists the basket items."),
    ".py": ("app/service.py", '"""Starts the order service."""\nx = 1\n',
            "Starts the order service."),
    ".sh": ("bin/nightly.sh", "#!/bin/sh\n# Runs the nightly job.\necho run\n",
            "Runs the nightly job."),
    ".sql": ("db/schema.sql", "-- Creates the order tables.\nSELECT 1;\n",
             "Creates the order tables."),
}

#: One documented file per newly covered extension: extension -> (path, text,
#: expected words). Each opens with its language's leading comment.
DOCUMENTED_NEWLY = {
    ".c": (
        "src/parser/lexer.c",
        "// Reads a source file and produces a stream of lexical tokens.\n"
        "#include \"lexer.h\"\n"
        "\n"
        "Token *next_token(Lexer *lexer) {\n"
        "    skip_whitespace(lexer);\n"
        "    if (is_digit(peek(lexer))) {\n"
        "        return read_number(lexer);\n"
        "    }\n"
        "    return read_symbol(lexer);\n"
        "}\n",
        "Reads a source file and produces a stream of lexical tokens.",
    ),
    ".h": (
        "include/parser/lexer.h",
        "/** Declares the public interface for the tokenizer used by the parser. */\n"
        "#ifndef LEXER_H\n"
        "#define LEXER_H\n"
        "\n"
        "typedef struct Lexer Lexer;\n"
        "\n"
        "Lexer *lexer_create(const char *source);\n"
        "void lexer_destroy(Lexer *lexer);\n"
        "\n"
        "#endif\n",
        "Declares the public interface for the tokenizer used by the parser.",
    ),
    ".cpp": (
        "src/engine/renderer.cpp",
        "/// Renders the current frame buffer to the active graphics context.\n"
        "#include \"renderer.hpp\"\n"
        "\n"
        "void Renderer::render(const Scene &scene) {\n"
        "    clear(context_);\n"
        "    for (const auto &obj : scene.objects()) {\n"
        "        draw(obj);\n"
        "    }\n"
        "    present(context_);\n"
        "}\n",
        "Renders the current frame buffer to the active graphics context.",
    ),
    ".cc": (
        "src/net/socket_pool.cc",
        "//! Manages a pool of reusable TCP sockets for outbound connections.\n"
        "#include \"socket_pool.hh\"\n"
        "\n"
        "SocketPool::SocketPool(size_t capacity) : capacity_(capacity) {}\n"
        "\n"
        "Socket *SocketPool::acquire() {\n"
        "    return sockets_.empty() ? create_socket() : take_from_pool();\n"
        "}\n",
        "Manages a pool of reusable TCP sockets for outbound connections.",
    ),
    ".hpp": (
        "include/engine/renderer.hpp",
        "/* Defines the renderer class responsible for drawing each scene frame. */\n"
        "#pragma once\n"
        "#include \"scene.hpp\"\n"
        "\n"
        "class Renderer {\n"
        "public:\n"
        "    explicit Renderer(void *context);\n"
        "    void render(const class Scene &scene);\n"
        "\n"
        "private:\n"
        "    void *context_;\n"
        "};\n",
        "Defines the renderer class responsible for drawing each scene frame.",
    ),
    ".hh": (
        "include/net/socket_pool.hh",
        "// Declares the socket pool interface used by outbound network clients.\n"
        "#pragma once\n"
        "#include <cstddef>\n"
        "\n"
        "class SocketPool {\n"
        "public:\n"
        "    explicit SocketPool(size_t capacity);\n"
        "    class Socket *acquire();\n"
        "\n"
        "private:\n"
        "    size_t capacity_;\n"
        "};\n",
        "Declares the socket pool interface used by outbound network clients.",
    ),
    ".rb": (
        "lib/billing/invoice.rb",
        "# Calculates line item totals and the final amount due for an invoice.\n"
        "class Invoice\n"
        "  attr_reader :items\n"
        "\n"
        "  def initialize(items)\n"
        "    @items = items\n"
        "  end\n"
        "\n"
        "  def total\n"
        "    items.sum(&:amount)\n"
        "  end\n"
        "end\n",
        "Calculates line item totals and the final amount due for an invoice.",
    ),
    ".swift": (
        "Sources/Networking/ApiClient.swift",
        "/// Sends HTTP requests to the backend API and decodes JSON responses.\n"
        "import Foundation\n"
        "\n"
        "final class ApiClient {\n"
        "    private let session = URLSession.shared\n"
        "\n"
        "    func send(_ request: URLRequest) {\n"
        "        session.dataTask(with: request).resume()\n"
        "    }\n"
        "}\n",
        "Sends HTTP requests to the backend API and decodes JSON responses.",
    ),
    ".go": (
        "internal/cache/store.go",
        "// Store provides a thread safe in memory cache with expiring entries.\n"
        "package cache\n"
        "\n"
        "import \"sync\"\n"
        "\n"
        "type Store struct {\n"
        "    mu   sync.Mutex\n"
        "    data map[string]string\n"
        "}\n"
        "\n"
        "func New() *Store {\n"
        "    return &Store{data: make(map[string]string)}\n"
        "}\n",
        "Store provides a thread safe in memory cache with expiring entries.",
    ),
    ".rs": (
        "src/compiler/tokenizer.rs",
        "//! Tokenizes Rust source text into a sequence of lexical tokens.\n"
        "pub struct Tokenizer<'a> {\n"
        "    input: &'a str,\n"
        "    pos: usize,\n"
        "}\n"
        "\n"
        "impl<'a> Tokenizer<'a> {\n"
        "    pub fn new(input: &'a str) -> Self {\n"
        "        Tokenizer { input, pos: 0 }\n"
        "    }\n"
        "}\n",
        "Tokenizes Rust source text into a sequence of lexical tokens.",
    ),
    ".php": (
        "app/services/PaymentGateway.php",
        "<?php\n"
        "\n"
        "// Charges a customer card and records the resulting transaction.\n"
        "namespace App\\Services;\n"
        "\n"
        "class PaymentGateway\n"
        "{\n"
        "    public function charge(Card $card, int $amountCents): Transaction\n"
        "    {\n"
        "        return $this->gateway->charge($card, $amountCents);\n"
        "    }\n"
        "}\n",
        "Charges a customer card and records the resulting transaction.",
    ),
    ".cs": (
        "Services/OrderProcessor.cs",
        "/// Processes incoming customer orders and updates inventory levels.\n"
        "using System;\n"
        "\n"
        "namespace Billing.Services\n"
        "{\n"
        "    public class OrderProcessor\n"
        "    {\n"
        "        public void Process(Order order)\n"
        "        {\n"
        "            Inventory.Reduce(order.Items);\n"
        "        }\n"
        "    }\n"
        "}\n",
        "Processes incoming customer orders and updates inventory levels.",
    ),
    ".css": (
        "styles/components/button.css",
        "@charset \"UTF-8\";\n"
        "\n"
        "/* Styles the primary call to action button across the site. */\n"
        ".button {\n"
        "  display: inline-block;\n"
        "  padding: 0.5rem 1rem;\n"
        "  border-radius: 4px;\n"
        "  background-color: var(--color-primary);\n"
        "}\n",
        "Styles the primary call to action button across the site.",
    ),
    ".html": (
        "templates/dashboard/summary.html",
        "<!doctype html>\n"
        "<!-- Renders a summary card of recent account activity. -->\n"
        "<html>\n"
        "  <body>\n"
        "    <section class=\"summary\">\n"
        "      <h1>Recent Activity</h1>\n"
        "    </section>\n"
        "  </body>\n"
        "</html>\n",
        "Renders a summary card of recent account activity.",
    ),
    ".kt": (
        "app/src/main/kotlin/util/DateFormatter.kt",
        "// Formats and parses calendar dates according to a fixed locale.\n"
        "package util\n"
        "\n"
        "import java.time.LocalDate\n"
        "import java.time.format.DateTimeFormatter\n"
        "\n"
        "object DateFormatter {\n"
        "    private val formatter = DateTimeFormatter.ISO_LOCAL_DATE\n"
        "\n"
        "    fun format(date: LocalDate): String = date.format(formatter)\n"
        "}\n",
        "Formats and parses calendar dates according to a fixed locale.",
    ),
    ".kts": (
        "buildSrc/src/main/kotlin/publish.gradle.kts",
        "/* Configures publishing of build artifacts to the internal repository. */\n"
        "plugins {\n"
        "    id(\"maven-publish\")\n"
        "}\n"
        "\n"
        "publishing {\n"
        "    publications {\n"
        "        create<MavenPublication>(\"release\") {\n"
        "            from(components[\"java\"])\n"
        "        }\n"
        "    }\n"
        "}\n",
        "Configures publishing of build artifacts to the internal repository.",
    ),
}

#: One file per newly covered language that opens with a licence header and
#: then a real description: language -> (path, text, expected words). The
#: licence must be skipped and the description recovered.
LICENCE_CONTROLS = {
    "c": (
        "src/utils/strings.c",
        "// Copyright held by the project maintainers. All rights reserved.\n"
        "// This is proprietary source code.\n"
        "\n"
        "// Converts between snake case and camel case identifier strings.\n"
        "#include \"strings.h\"\n"
        "\n"
        "char *to_camel_case(const char *input) {\n"
        "    return convert(input, CAMEL);\n"
        "}\n",
        "Converts between snake case and camel case identifier strings.",
    ),
    "cpp": (
        "src/math/vector.cpp",
        "/* Copyright notice for internal use only. */\n"
        "\n"
        "/// Computes the dot product and cross product of two 3D vectors.\n"
        "#include \"vector.hpp\"\n"
        "\n"
        "double Vector3::dot(const Vector3 &other) const {\n"
        "    return x * other.x + y * other.y + z * other.z;\n"
        "}\n",
        "Computes the dot product and cross product of two 3D vectors.",
    ),
    "csharp": (
        "Billing/InvoiceExporter.cs",
        "/* SPDX-License-Identifier: Proprietary */\n"
        "\n"
        "/// Exports invoice records to a downloadable CSV file.\n"
        "using System.IO;\n"
        "\n"
        "namespace Billing\n"
        "{\n"
        "    public static class InvoiceExporter\n"
        "    {\n"
        "        public static void Export(Invoice invoice, Stream output) =>\n"
        "            Writer.Write(invoice, output);\n"
        "    }\n"
        "}\n",
        "Exports invoice records to a downloadable CSV file.",
    ),
    "go": (
        "pkg/storage/writer.go",
        "// Copyright held by the repository owners.\n"
        "\n"
        "// Writer appends encoded records to the underlying storage file.\n"
        "package storage\n"
        "\n"
        "type Writer struct {\n"
        "    file *os.File\n"
        "}\n"
        "\n"
        "func (w *Writer) Append(record []byte) error {\n"
        "    _, err := w.file.Write(record)\n"
        "    return err\n"
        "}\n",
        "Writer appends encoded records to the underlying storage file.",
    ),
    "rust": (
        "src/numerics/matrix.rs",
        "// Copyright (c) the contributors.\n"
        "\n"
        "//! Multiplies and inverts small fixed size matrices.\n"
        "pub struct Matrix4 {\n"
        "    data: [[f32; 4]; 4],\n"
        "}\n"
        "\n"
        "impl Matrix4 {\n"
        "    pub fn identity() -> Self {\n"
        "        Matrix4 { data: [[0.0; 4]; 4] }\n"
        "    }\n"
        "}\n",
        "Multiplies and inverts small fixed size matrices.",
    ),
    "swift": (
        "Sources/Models/UserProfile.swift",
        "// All rights reserved by the application authors.\n"
        "\n"
        "/// Represents a user profile with display name and avatar URL.\n"
        "struct UserProfile {\n"
        "    let displayName: String\n"
        "    let avatarURL: URL?\n"
        "}\n"
        "\n"
        "extension UserProfile {\n"
        "    static let empty = UserProfile(displayName: \"\", avatarURL: nil)\n"
        "}\n",
        "Represents a user profile with display name and avatar URL.",
    ),
    "kotlin": (
        "app/src/main/kotlin/model/Account.kt",
        "// Copyright belongs to the application owners.\n"
        "\n"
        "// Represents a bank account with balance and currency code.\n"
        "package model\n"
        "\n"
        "data class Account(\n"
        "    val id: String,\n"
        "    val balance: Long,\n"
        "    val currency: String\n"
        ")\n",
        "Represents a bank account with balance and currency code.",
    ),
    "php": (
        "app/controllers/AccountController.php",
        "<?php\n"
        "\n"
        "// Copyright of the application vendor. All rights reserved.\n"
        "\n"
        "// Handles HTTP requests for viewing and updating account settings.\n"
        "namespace App\\Controllers;\n"
        "\n"
        "class AccountController\n"
        "{\n"
        "    public function show(int $accountId): Response\n"
        "    {\n"
        "        return Response::json(Account::find($accountId));\n"
        "    }\n"
        "}\n",
        "Handles HTTP requests for viewing and updating account settings.",
    ),
    "css": (
        "styles/base/reset.css",
        "/* Copyright the design system authors. */\n"
        "\n"
        "/* Resets default browser margin and padding on common elements. */\n"
        "body, .ledger-sheet, figure {\n"
        "  margin: 0;\n"
        "  padding: 0;\n"
        "}\n",
        "Resets default browser margin and padding on common elements.",
    ),
    "html": (
        "templates/layout/base.html",
        "<!doctype html>\n"
        "<!-- Copyright the site owners. All rights reserved. -->\n"
        "\n"
        "<!-- Defines the shared page layout used by every template. -->\n"
        "<html>\n"
        "  <head></head>\n"
        "  <body></body>\n"
        "</html>\n",
        "Defines the shared page layout used by every template.",
    ),
    "ruby": (
        "lib/reports/monthly_report.rb",
        "=begin\n"
        "Copyright held by the reporting team.\n"
        "=end\n"
        "\n"
        "# Builds a monthly financial summary grouped by department.\n"
        "class MonthlyReport\n"
        "  def initialize(entries)\n"
        "    @entries = entries\n"
        "  end\n"
        "\n"
        "  def build\n"
        "    @entries.group_by(&:department)\n"
        "  end\n"
        "end\n",
        "Builds a monthly financial summary grouped by department.",
    ),
}


# ---------------------------------------------------------------------------
# The harness
# ---------------------------------------------------------------------------

def _write_repo(root, files):
    """Write a fixture repository from literal contents.

    @param root: the repository folder to create (pathlib.Path)
    @param files: repository-relative path -> text or exact bytes (dict)
    @return: the repository folder (pathlib.Path)
    """
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        # text is written as UTF-8 bytes so line endings stay exactly as given
        data = content if isinstance(content, bytes) else content.encode("utf-8")
        path.write_bytes(data)
    return root


def _config(capture, **overrides):
    """A default scan configuration with the capture switch set.

    @param capture: whether the explain capture is on (bool)
    @param overrides: ScanConfig attributes to replace (dict)
    @return: the configuration (ScanConfig)
    """
    cfg = ScanConfig()
    # an attribute set, so the real scan runs whether or not the field exists
    cfg.explain_capture = capture
    for name, value in overrides.items():
        setattr(cfg, name, value)
    return cfg


def _run(repo, out, capture=True, **overrides):
    """Scan `repo` into `out` through the real pipeline and prove the harness ran.

    @param repo: the fixture repository (pathlib.Path)
    @param out: the run directory (pathlib.Path)
    @param capture: whether the explain capture is on (bool)
    @param overrides: ScanConfig attributes to replace (dict)
    @return: the run directory (pathlib.Path)
    """
    pipeline.advance(repo, _config(capture, **overrides), out, deterministic=True)
    assert (out / "inventory.json").is_file(), (
        "the scan harness wrote no inventory.json")
    assert (out / "results" / "symbols.json").is_file(), (
        "the scan harness wrote no results/symbols.json")
    return out


def _scan(tmp_path, files, capture=True, **overrides):
    """Write a fixture repository and scan it once.

    @param tmp_path: the test's temporary folder (pathlib.Path)
    @param files: repository-relative path -> text or bytes (dict)
    @param capture: whether the explain capture is on (bool)
    @param overrides: ScanConfig attributes to replace (dict)
    @return: the repository and the run directory (tuple of pathlib.Path)
    """
    repo = _write_repo(tmp_path / "repo", files)
    return repo, _run(repo, tmp_path / "run", capture, **overrides)


def _capture(out):
    """The capture artifact the scan wrote, read as JSON.

    @param out: the run directory (pathlib.Path)
    @return: the artifact (dict)
    """
    path = out / CAPTURE_PATH
    assert path.is_file(), "capture artifact absent: results/text_capture.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _inventory(out):
    """The run's inventory.json, read as JSON.

    @param out: the run directory (pathlib.Path)
    @return: the inventory (dict)
    """
    return json.loads((out / "inventory.json").read_text(encoding="utf-8"))


def _manifest_paths(out):
    """Every unit path the run's manifest records.

    @param out: the run directory (pathlib.Path)
    @return: the manifest paths (set of str)
    """
    return {row["path"] for row in _inventory(out)["manifest"]}


def _file_rows(out):
    """The symbols artifact's file rows, keyed by unit path.

    @param out: the run directory (pathlib.Path)
    @return: unit path -> file row (dict)
    """
    artifact = json.loads(
        (out / "results" / "symbols.json").read_text(encoding="utf-8"))
    return {row["uid"]: row for row in artifact["files"]}


def _sha1_12(text):
    """The 12-hex sha1 the manifest records for a decoded text.

    @param text: the decoded file text (str)
    @return: the first twelve hex digits of its sha1 (str)
    """
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def _after_line(text, count):
    """The offset just past the `count`-th newline, splitting on "\\n" only.

    @param text: the text to measure (str)
    @param count: how many newline-terminated lines to keep (int)
    @return: the offset, or len(text) when the text has fewer lines (int)
    """
    offset = 0
    for _ in range(count):
        found = text.find("\n", offset)
        if found == -1:
            return len(text)
        offset = found + 1
    return offset


def _spy_repository_opens(monkeypatch, repo):
    """Count every open of a file under the repository during a scan.

    Logic: wraps both doors a read takes -- pathlib's Path.open, which
    read_bytes and read_text pass through, and the builtin open.

    @param monkeypatch: pytest's patcher (MonkeyPatch)
    @param repo: the fixture repository (pathlib.Path)
    @return: repository-relative path -> number of opens, filled as the scan runs (Counter)
    """
    root = os.path.normcase(os.path.abspath(str(repo))) + os.sep
    opens = collections.Counter()
    real_path_open = pathlib.Path.open
    real_open = builtins.open

    def record(target):
        """Count `target` when it lies under the repository."""
        full = os.path.normcase(os.path.abspath(os.fspath(target)))
        if full.startswith(root):
            opens[full[len(root):].replace(os.sep, "/")] += 1

    def path_open(self, *args, **kwargs):
        """Path.open, counted."""
        record(self)
        return real_path_open(self, *args, **kwargs)

    def plain_open(file, *args, **kwargs):
        """The builtin open, counted when it is given a path."""
        if isinstance(file, (str, os.PathLike)):
            record(file)
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(pathlib.Path, "open", path_open)
    monkeypatch.setattr(builtins, "open", plain_open)
    return opens


def _spy_dumps(monkeypatch):
    """Record, in order, every artifact the pipeline writes through _dump_json.

    @param monkeypatch: pytest's patcher (MonkeyPatch)
    @return: the written file names, appended as the scan runs (list of str)
    """
    written = []
    real_dump = pipeline._dump_json

    def dump(path, data):
        """_dump_json, recorded by file name."""
        written.append(pathlib.Path(path).name)
        return real_dump(path, data)

    monkeypatch.setattr(pipeline, "_dump_json", dump)
    return written


def _admitted_extensions():
    """Every extension some include list admits, drawn from the lists themselves.

    @return: the admitted extensions (set of str)
    """
    return set(langs.ENGINE_DEFAULT_INCLUDE_EXT) | set(MAPLLM_EXTRA_INCLUDE_EXT)


def _covered_by_the_contract():
    """The contract's covered-extension expression, evaluated from the engine's data.

    @return: every naming extension of every language plus the grammarless table's keys (set of str)
    """
    named = set()
    for spec in langs.LANGS:
        named |= set(spec.naming_exts)
    return named | set(langs._GRAMMARLESS_BLANK_CONFIG)


def _graph_of(out):
    """The run's units as the lane's task builder reads them.

    @param out: the run directory (pathlib.Path)
    @return: an object carrying uids, symbols and targets (SimpleNamespace)
    """
    return types.SimpleNamespace(uids=sorted(_manifest_paths(out)),
                                 symbols={}, targets={})


# ---------------------------------------------------------------------------
# The seam's guarantees, one pin each
# ---------------------------------------------------------------------------

def test_every_manifest_path_and_no_other_gets_a_capture_record(tmp_path):
    """The capture's records are exactly the manifest's paths.

    Logic: a minified file and an excluded file are skipped by the walk and
    must get no record; every manifest row gets one, keyed by its path
    verbatim, including a non-ASCII name, which the artifact escapes.
    """
    files = {
        "src/app.py": '"""Runs the app."""\nx = 1\n',
        "src/café.py": "y = 2\n",
        "web/bundle.js": "var a=1;" * 120 + "\n",
        "web/old_ambit_probe_x.js": "var b = 2;\n",
    }
    _repo, out = _scan(tmp_path, files)
    inventory = _inventory(out)
    manifest = _manifest_paths(out)
    skipped = inventory["skipped_detail"]
    assert manifest == {"src/app.py", "src/café.py"}, manifest
    assert "web/bundle.js" in skipped.get("minified", []), skipped
    assert "web/old_ambit_probe_x.js" in skipped.get("excluded_glob", []), skipped

    capture = _capture(out)
    assert set(capture["captures"]) == manifest, sorted(capture["captures"])
    raw = (out / CAPTURE_PATH).read_bytes()
    assert raw.isascii(), "the capture was not written with ASCII escapes"
    assert b"caf\\u00e9.py" in raw, "the non-ASCII key was not escaped verbatim"


def test_the_symbols_pass_and_the_capture_read_the_inventorys_own_text(
        tmp_path, monkeypatch):
    """The single-reader rule: one decode per file feeds every reader.

    Logic: a clean-UTF-8 CRLF file is the planted control -- a second reader
    that translates line endings yields a different text, so its hash leaves
    the manifest's. First the text the symbols pass consumed is hashed
    against the manifest; then every capture record's sha1 must echo it.
    """
    crlf = b'"""Reads the ledger."""\r\nx = 1\r\ny = 2\r\n'
    files = {"src/crlf.py": crlf, "src/plain.py": "z = 3\n"}
    consumed = {}
    real_raw = symbols.FileCache.raw

    def recording_raw(self, uid):
        """FileCache.raw, recording the text each unit was read as."""
        text = real_raw(self, uid)
        consumed[uid] = text
        return text

    monkeypatch.setattr(symbols.FileCache, "raw", recording_raw)
    _repo, out = _scan(tmp_path, files)
    manifest = {row["path"]: row["sha1"] for row in _inventory(out)["manifest"]}
    assert b"\r\n" in crlf and "src/crlf.py" in consumed, (
        "the CRLF control never reached the symbols pass")
    mismatched = {uid: (_sha1_12(text), manifest[uid])
                  for uid, text in consumed.items()
                  if _sha1_12(text) != manifest[uid]}
    assert not mismatched, (
        "the symbols pass read a text whose hash is not the manifest's "
        "(consumed, manifest): %r" % mismatched)

    capture = _capture(out)
    for path, sha1 in manifest.items():
        assert capture["captures"][path]["sha1"] == sha1, path


def test_the_excerpt_stays_inside_the_recorded_bounds_and_names_what_cut_it(
        tmp_path):
    """Bounds, the bound that cut, the tie, code points, "\\n" only.

    Logic: one file per state -- uncut, cut by lines, cut by characters, and
    the tie where both bounds end at the same point, which records "chars".
    Characters count code points (a non-BMP character counts once) and lines
    split on "\\n" only, so a vertical tab, a form feed or U+2028 inside a
    line is never a break.
    """
    line_bound, char_bound = CONTRACT_BOUNDS["lines"], CONTRACT_BOUNDS["chars"]
    texts = {
        "b/short.py": "x = 1\ny = 2\n",
        "b/lines.py": "v = 1\n" * (line_bound + 50),
        "b/chars.py": ("# " + "c" * 297 + "\n") * 40,
        # every line is exactly char_bound / line_bound code points, newline included
        "b/tie.py": ("# " + "t" * (char_bound // line_bound - 3) + "\n")
                    * (line_bound + 10),
        # one non-BMP character per line: counted in UTF-16 units the cut would
        # land ~84 characters early; the 8192-byte binary probe ends inside
        # the ASCII run, so the file is read as the text it is
        "b/wide.py": ("# " + "a" * 90 + "\U0001d518" + "\n") * 100,
        "b/seps.py": "a = 1  # \x0b \x0c   kept\n" * (line_bound + 60),
    }
    _repo, out = _scan(tmp_path, texts)
    capture = _capture(out)
    assert capture["bounds"] == CONTRACT_BOUNDS, capture["bounds"]
    expected = {
        "b/short.py": (texts["b/short.py"], None),
        "b/lines.py": (texts["b/lines.py"][:_after_line(texts["b/lines.py"],
                                                        line_bound)], "lines"),
        "b/chars.py": (texts["b/chars.py"][:char_bound], "chars"),
        "b/tie.py": (texts["b/tie.py"][:char_bound], "chars"),
        "b/wide.py": (texts["b/wide.py"][:char_bound], "chars"),
        "b/seps.py": (texts["b/seps.py"][:_after_line(texts["b/seps.py"],
                                                      line_bound)], "lines"),
    }
    assert _after_line(texts["b/tie.py"], line_bound) == char_bound, (
        "the tie fixture does not end both bounds at the same point")
    for path, (excerpt, hit) in expected.items():
        record = capture["captures"][path]
        assert record["excerpt"] == excerpt, (path, len(record["excerpt"]))
        assert record["excerpt_bound_hit"] == hit, (path, record["excerpt_bound_hit"])
        assert len(record["excerpt"]) <= char_bound, path


def test_the_capture_switch_is_off_by_default_and_outside_every_reuse_key(
        tmp_path):
    """The gate is a named switch, off by default, and only the
    capture artifact sits behind it.

    Logic: the field exists, defaults False, and is in neither config_hash's
    keys nor the reuse keys; scan.json records it. An off-run writes no
    capture, an on-run writes one, and the ungated description path and the
    config hash are identical either way.
    """
    fields = {field.name: field for field in dataclasses.fields(ScanConfig)}
    assert "explain_capture" in fields, "explain_capture is not a ScanConfig field"
    assert ScanConfig().explain_capture is False
    assert "explain_capture" not in symbols._CONFIG_HASH_KEYS
    assert "explain_capture" not in pipeline._SEMANTIC_CFG_KEYS
    assert symbols.config_hash(_config(True)) == symbols.config_hash(_config(False))

    files = {"app/main.py": '"""Starts the app."""\nx = 1\n',
             "app/util.sh": "# Cleans the cache.\nrm -f c\n"}
    repo = _write_repo(tmp_path / "repo", files)
    on = _run(repo, tmp_path / "on", capture=True)
    off = _run(repo, tmp_path / "off", capture=False)
    assert (on / CAPTURE_PATH).is_file(), "an on-run wrote no capture"
    assert not (off / CAPTURE_PATH).exists(), "an off-run wrote a capture"
    recorded = {name: json.loads((run / "scan.json").read_text(encoding="utf-8"))
                ["config"].get("explain_capture") for name, run in
                (("on", on), ("off", off))}
    assert recorded == {"on": True, "off": False}, recorded
    descs_on = {uid: row.get("desc") for uid, row in _file_rows(on).items()}
    descs_off = {uid: row.get("desc") for uid, row in _file_rows(off).items()}
    assert descs_on == descs_off and any(descs_on.values()), (descs_on, descs_off)


def test_the_bom_led_sample_is_stored_without_its_mark_and_read_with_it(tmp_path):
    """The corpus's BOM-led sample is stored without the mark and given back with it.

    Logic: the stored bytes must not start with the mark, so every tool that
    reads the repository as source can read the file; the file a test hands
    the reader is the mark followed by exactly the stored bytes, so the
    reader is still tested on a file led by the mark.
    """
    stored = (_samples.FIXTURES / "desc_corpus" / BOM_LED).read_bytes()
    assert not stored.startswith(BOM), "the stored sample still starts with the mark"
    marked = _bom_led_file(tmp_path, stored).read_bytes()
    assert marked.startswith(BOM) and marked[len(BOM):] == stored


def test_the_unified_reader_reproduces_every_recorded_description_byte_for_byte(tmp_path):
    """The retirement proof for the twelve covered extensions.

    Logic: the named corpus is fixed by the sha256 of every file, and its
    golden descriptions were recorded through the reader as it stood before
    the seam. The reader must return each one exactly, quirks included, so
    the pin proves the unified reader equivalent to that earlier one; a
    quirk's correction never rides inside this proof. The BOM-led sample is
    read from the marked file written at test time, the bytes the golden
    hash was recorded over.
    """
    golden = json.loads((CORPUS / "GOLDEN.json").read_text(encoding="utf-8"))
    recorded = golden["files"]
    on_disk = {path.relative_to(CORPUS).as_posix() for path in CORPUS.rglob("*")
               if path.is_file() and path.name != "GOLDEN.json"}
    assert on_disk == set(recorded), (
        "corpus and golden disagree: unrecorded %r, missing %r"
        % (sorted(on_disk - set(recorded)), sorted(set(recorded) - on_disk)))
    extensions = {pathlib.PurePosixPath(path).suffix for path in recorded}
    assert extensions == set(COVERED_BEFORE_THE_SEAM), sorted(extensions)
    assert any(entry["desc"] for entry in recorded.values()), (
        "no corpus file has a description, so equality would prove nothing")

    differing = {}
    assert BOM_LED in recorded, "the corpus no longer records its BOM-led sample"
    for path, entry in sorted(recorded.items()):
        raw = (CORPUS / path).read_bytes()
        if path == BOM_LED:
            raw = _bom_led_file(tmp_path, raw).read_bytes()
            assert raw.startswith(BOM)
        assert hashlib.sha256(raw).hexdigest() == entry["sha256"], (
            "corpus file changed: " + path)
        text = raw.decode("utf-8", errors="replace")
        words = symbols.extract_desc(text, pathlib.PurePosixPath(path).suffix)
        if words != entry["desc"]:
            differing[path] = (entry["desc"], words)
    assert not differing, "the reader no longer reproduces: %r" % differing


def test_every_newly_covered_extension_yields_its_documented_words(tmp_path):
    """Every extension the seam newly covers is read.

    Logic: the newly covered set is the contract's expression minus the twelve,
    every one of them admitted by some include list. Each documented fixture's
    words must reach the symbols artifact's ungated description, and for every
    newly covered language a licence header followed by a real description
    must yield the description.
    """
    newly = _covered_by_the_contract() - set(COVERED_BEFORE_THE_SEAM)
    assert set(DOCUMENTED_NEWLY) == newly, (
        "fixtures and the newly covered set differ: %r"
        % sorted(set(DOCUMENTED_NEWLY) ^ newly))
    assert newly <= _admitted_extensions(), sorted(newly - _admitted_extensions())
    assert LICENCE_CONTROLS, "no licence controls to run"
    files = {path: text for path, text, _words in DOCUMENTED_NEWLY.values()}
    files.update({path: text for path, text, _words in LICENCE_CONTROLS.values()})
    _repo, out = _scan(tmp_path, files, capture=False,
                       include_ext=sorted(_admitted_extensions()))
    rows = _file_rows(out)
    expected = {path: words for path, _text, words in DOCUMENTED_NEWLY.values()}
    expected.update({path: words
                     for path, _text, words in LICENCE_CONTROLS.values()})
    assert set(expected) <= set(rows), sorted(set(expected) - set(rows))
    wrong = {path: (words, rows[path].get("desc"))
             for path, words in sorted(expected.items())
             if rows[path].get("desc") != words}
    assert not wrong, "words not recovered (expected, got): %r" % wrong


def test_each_capture_record_states_found_none_or_unread_honestly(tmp_path):
    """The three word-states, each only where it is true.

    Logic: a documented file is found with its words; an undocumented file in
    a covered language is none, with no words; an uncovered extension and a
    lossy decode are unread. No record carries words unless it is found, the
    lane's loader accepts the real artifact, and a record contradicting its
    state is refused at load.
    """
    files = {
        "src/doc.py": '"""Reads the ledger."""\nx = 1\n',
        "src/bare.py": "x = 1\n",
        "src/notes.lua": "-- A comment no reader is declared for.\nx = 1\n",
        "src/latin.py": b'"""Caf\xe9 ledger."""\nx = 1\n',
    }
    include = list(ScanConfig().include_ext) + [".lua"]
    _repo, out = _scan(tmp_path, files, include_ext=include)
    capture = _capture(out)
    records = capture["captures"]
    assert set(records) == set(files), sorted(records)
    assert records["src/doc.py"]["leading_words_state"] == "found"
    assert records["src/doc.py"]["leading_words"] == "Reads the ledger."
    assert records["src/bare.py"]["leading_words_state"] == "none"
    assert records["src/notes.lua"]["leading_words_state"] == "unread"
    assert records["src/latin.py"]["decode"] == "lossy"
    assert records["src/latin.py"]["leading_words_state"] == "unread"
    for collection in ("captures", "docs"):
        for path, record in (capture.get(collection) or {}).items():
            state = record["leading_words_state"]
            assert state in ("found", "none", "unread"), (path, state)
            assert ("leading_words" in record) == (state == "found"), path

    explain_stage.read_capture(capture)
    contradicting = json.loads(json.dumps(capture))
    contradicting["captures"]["src/doc.py"]["leading_words_state"] = "none"
    with pytest.raises(explain_stage.CaptureRefused):
        explain_stage.read_capture(contradicting)


def test_the_run_directory_alone_yields_the_identical_task(tmp_path, monkeypatch):
    """The engine half: the capture stands alone.

    Logic: the task from the run as scanned must carry the captured excerpt.
    The run directory is then copied, the repository deleted and scan.json's
    repository path made unresolvable: the copy yields the identical task and
    opens nothing under the repository. With one record removed, that file is
    answered as not captured.
    """
    marker = "seamexcerptmarker71"
    files = {"app/main.py": '"""Starts the app."""\nx = 1\n# %s\n' % marker,
             "app/util.py": "y = 2\n"}
    repo, out = _scan(tmp_path, files)
    _capture(out)
    graph = _graph_of(out)
    first = explain_stage.build_task_from_run(str(out), graph)
    assert marker in first, "the task does not carry the captured excerpt"

    copied = tmp_path / "copied"
    shutil.copytree(out, copied)
    shutil.rmtree(repo)
    scan_meta = json.loads((copied / "scan.json").read_text(encoding="utf-8"))
    scan_meta["repo"] = str(tmp_path / "nowhere")
    (copied / "scan.json").write_text(json.dumps(scan_meta), encoding="utf-8")
    opens = _spy_repository_opens(monkeypatch, repo)
    second = explain_stage.build_task_from_run(str(copied), graph)
    assert second == first, "the task changed without the repository"
    assert not opens, "assembly opened files under the repository: %r" % opens

    artifact = json.loads((copied / CAPTURE_PATH).read_text(encoding="utf-8"))
    del artifact["captures"]["app/util.py"]
    (copied / CAPTURE_PATH).write_text(json.dumps(artifact), encoding="utf-8")
    third = explain_stage.build_task_from_run(str(copied), graph)
    section = third.split("## app/util.py", 1)[1]
    assert explain_stage.words_sentence({}, "app/util.py") in section, section


def test_coverage_the_reader_and_the_page_agree_for_every_admitted_extension():
    """One covered set, read the same way by the reader and the page.

    Logic: for every admitted extension, and for one uncovered control
    extension, membership in the contract's covered expression, the reader
    finding words on a documented fixture, and own_words making a claim must
    all agree. Then the engine's one exported constant must equal that
    expression, so no gate can re-hardcode its own list.
    """
    covered = _covered_by_the_contract()
    fixtures = dict(DOCUMENTED_BEFORE)
    fixtures.update(DOCUMENTED_NEWLY)
    fixtures[".lua"] = ("tools/build.lua", "-- Builds the bundle.\nx = 1\n",
                        "Builds the bundle.")
    population = _admitted_extensions() | {".lua"}
    assert ".lua" not in covered, "the uncovered control is covered"
    assert population <= set(fixtures), sorted(population - set(fixtures))

    disagreeing = {}
    for extension in sorted(population):
        path, text, _words = fixtures[extension]
        words = symbols.extract_desc(text, extension)
        claim = explain.own_words(path, words)
        answers = (extension in covered, bool(words), claim is not None)
        if len(set(answers)) != 1:
            disagreeing[extension] = answers
    assert not disagreeing, (
        "(covered, reader found words, own_words claims) disagree: %r"
        % disagreeing)
    assert set(langs.DESC_COVERED_EXTS) == covered


def test_a_newly_covered_files_words_reach_the_page_through_own_words(tmp_path):
    """The words arrive on the page through its real consumer.

    Logic: the scan's run directory is drawn by the page builder, and each
    newly covered file's node carries its words as its own -- from own_words,
    not merely from the reader.
    """
    assert DOCUMENTED_NEWLY, "no newly covered fixtures to run"
    files = {path: text for path, text, _words in DOCUMENTED_NEWLY.values()}
    _repo, out = _scan(tmp_path, files, capture=False,
                       include_ext=sorted(_admitted_extensions()))
    nodes = {node["id"]: node for node in build_data(str(out))["nodes"]}
    assert set(files) <= set(nodes), sorted(set(files) - set(nodes))
    missing = {path: (words, nodes[path]["ex"].get("own"))
               for path, _text, words in DOCUMENTED_NEWLY.values()
               if nodes[path]["ex"].get("own") != words}
    assert not missing, "words not on the page (expected, got): %r" % missing


def test_a_document_names_a_unit_only_by_an_exact_unique_path_suffix(tmp_path):
    """The names-file rule and its controls.

    Logic: a token attaches only when it is a "/"-suffix of exactly one
    manifest path. A name two units share attaches to neither; app.pyc and
    the line reference app.py:12 are whole tokens matching nothing; mylib/
    never matches lib/; a backslash path and a leading ./ are normalised;
    every match records its token.
    """
    files = {
        "app.py": "a = 1\n",
        "pkg/app.py": "b = 2\n",
        "lib/core.py": "c = 3\n",
        "docs/guide.md": ("See app.py, app.pyc, lib/core.py and "
                          ".\\lib\\core.py for details.\n"),
    }
    _repo, out = _scan(tmp_path, files)
    beside = _capture(out)["beside_docs"]
    named = {unit: [entry for entry in entries if entry["why"] == "names-file"]
             for unit, entries in beside.items()}
    assert named.get("lib/core.py") == [
        {"doc": "docs/guide.md", "why": "names-file", "token": "lib/core.py"}], (
        named.get("lib/core.py"))
    assert not named.get("app.py") and not named.get("pkg/app.py"), (
        "a shared name attached to a unit: %r" % named)
    all_tokens = {entry.get("token") for entries in named.values()
                  for entry in entries}
    assert "app.pyc" not in all_tokens

    isolating = tmp_path / "isolating"
    isolating.mkdir()
    files = {"app.py": "a = 1\n", "lib/app2.py": "b = 2\n",
             "docs/notes.md": "It fails at app.py:12 and in lib/app2.py today.\n"}
    _repo, out = _scan(isolating, files)
    named = {unit: [entry for entry in entries if entry["why"] == "names-file"]
             for unit, entries in _capture(out)["beside_docs"].items()}
    assert named.get("lib/app2.py"), "the document was never tokenised"
    assert not named.get("app.py"), (
        "a line reference attached to the one app.py: %r" % named.get("app.py"))

    boundary = tmp_path / "boundary"
    boundary.mkdir()
    files = {"lib/app.py": "a = 1\n", "lib/other.py": "b = 2\n",
             "docs/a.md": "Read mylib/app.py first.\n",
             "docs/b.md": "Read lib/other.py first.\n"}
    _repo, out = _scan(boundary, files)
    named = {unit: [entry for entry in entries if entry["why"] == "names-file"]
             for unit, entries in _capture(out)["beside_docs"].items()}
    assert named.get("lib/other.py"), "the boundary control never matched"
    assert not named.get("lib/app.py"), (
        "mylib/app.py matched lib/app.py: %r" % named.get("lib/app.py"))


def test_same_folder_documents_come_from_the_one_shared_predicate(
        tmp_path, monkeypatch):
    """Same-folder associations are neighbourhood_docs' own answer.

    Logic: the engine's predicate is wrapped to record its calls; it must be
    consulted for every unit, and each unit's same-folder documents must equal
    its answer over the run's documents.
    """
    calls = []
    real_predicate = explain.neighbourhood_docs

    def recording_predicate(uid, enumerated_paths):
        """neighbourhood_docs, recording which unit asked."""
        calls.append(uid)
        return real_predicate(uid, enumerated_paths)

    monkeypatch.setattr(explain, "neighbourhood_docs", recording_predicate)
    files = {"src/a.py": "a = 1\n", "src/b.py": "b = 2\n", "lib/c.py": "c = 3\n",
             "src/README.md": "About src.\n", "src/notes.txt": "Notes.\n",
             "lib/guide.rst": "Guide.\n", "top.md": "Top.\n"}
    _repo, out = _scan(tmp_path, files)
    capture = _capture(out)
    documents = sorted(capture["docs"])
    manifest = _manifest_paths(out)
    assert set(calls) == manifest, (
        "the predicate was not consulted for every unit: %r" % sorted(calls))
    for uid in sorted(manifest):
        same_folder = [entry["doc"] for entry in capture["beside_docs"].get(uid, [])
                       if entry["why"] == "same-folder"]
        assert same_folder == real_predicate(uid, documents), uid
    assert capture["beside_docs"]["src/a.py"], "no same-folder association at all"


def test_a_readme_beside_a_unit_becomes_a_document_and_never_a_unit(tmp_path):
    """A document is captured and associated, never manifested.

    Logic: with the default include list, a README.md beside a unit gets a
    documents entry and a same-folder association, and no manifest row, no
    capture record and no symbols row.
    """
    files = {"svc/server.py": '"""Serves the API."""\nx = 1\n',
             "svc/README.md": "The service folder.\n"}
    _repo, out = _scan(tmp_path, files)
    assert "svc/server.py" in _manifest_paths(out)
    assert "svc/README.md" not in _manifest_paths(out)
    capture = _capture(out)
    entry = capture["docs"].get("svc/README.md")
    assert entry, "the README was not captured as a document"
    assert len(entry["sha1"]) == 12 and entry["excerpt"].startswith("The service")
    assert {"doc": "svc/README.md", "why": "same-folder"} in (
        capture["beside_docs"].get("svc/server.py", []))
    assert "svc/README.md" not in capture["captures"]
    assert "svc/README.md" not in _file_rows(out)


def test_a_document_must_pass_every_inventory_filter_but_the_extension(tmp_path):
    """A document is refused by every filter except the extension one.

    Logic: the two named plants -- a Markdown file named for credentials and a node_modules
    README -- are refused before the extension filter by name and by folder.
    The four other arms, one per remaining inventory filter, reach the
    extension filter first, which is exactly where a producer that skipped the remaining
    filters would accept them: a too-large, a binary, a minified and an
    excluded-glob document. All six are refused; a plain README beside the
    same unit is accepted.
    """
    files = {
        "svc/server.py": "x = 1\n",
        "svc/README.md": "About the service.\n",
        "svc/credentials.md": "Not a document.\n",
        "svc/node_modules/README.md": "Not a document.\n",
        "svc/huge.md": ("A long line of prose about svc/server.py here.\n") * 120,
        "svc/blob.md": b"\x00\x01" * 600,
        "svc/packed.md": "w" * 2000 + "\n",
        "svc/draft_ambit_probe_note.md": "Not a document.\n",
    }
    _repo, out = _scan(tmp_path, files, max_file_bytes=4000)
    arms = ("svc/huge.md", "svc/blob.md", "svc/packed.md",
            "svc/draft_ambit_probe_note.md")
    extension_skips = set(_inventory(out)["skipped_detail"].get("extension", []))
    assert set(arms) <= extension_skips, (
        "an arm never reached the extension filter: %r"
        % sorted(set(arms) - extension_skips))

    capture = _capture(out)
    documents = set(capture["docs"])
    assert "svc/README.md" in documents, "the plain README was not accepted"
    refused = set(arms) | {"svc/credentials.md", "svc/node_modules/README.md"}
    associated = {entry["doc"] for entries in capture["beside_docs"].values()
                  for entry in entries}
    assert not refused & documents, sorted(refused & documents)
    assert not refused & associated, sorted(refused & associated)


def test_the_inventory_and_the_capture_are_written_and_rebuilt_together(
        tmp_path, monkeypatch):
    """The rebuild cases: both artifacts, one read, capture first.

    Logic: an off-run then an on-run over the same run directory; a capture
    deleted under a present inventory; and a recorded bound that differs from
    the engine's. Each enabled run writes the capture and then the inventory,
    and opens each repository file exactly once.
    """
    files = {"app/main.py": '"""Starts the app."""\nx = 1\n',
             "app/util.py": "y = 2\n"}
    repo = _write_repo(tmp_path / "repo", files)
    out = tmp_path / "run"
    _run(repo, out, capture=False)
    assert not (out / CAPTURE_PATH).exists()

    def enabled_run():
        """One enabled run, returning what it wrote and what it opened."""
        with monkeypatch.context() as patch:
            written = _spy_dumps(patch)
            opens = _spy_repository_opens(patch, repo)
            _run(repo, out, capture=True)
        return written, opens

    for case in ("off then on", "orphan inventory", "recorded bounds differ"):
        if case == "orphan inventory":
            (out / CAPTURE_PATH).unlink()
        if case == "recorded bounds differ":
            meta = json.loads((out / "scan.json").read_text(encoding="utf-8"))
            meta["capture_bounds"] = {"lines": 1, "chars": 1}
            (out / "scan.json").write_text(json.dumps(meta), encoding="utf-8")
        written, opens = enabled_run()
        _capture(out)
        assert "text_capture.json" in written and "inventory.json" in written, (
            case, written)
        assert written.index("text_capture.json") < written.index("inventory.json"), (
            case, written)
        assert {path: opens[path] for path in files} == {path: 1 for path in files}, (
            case, dict(opens))


def test_an_excerpt_is_the_files_own_text_and_hashes_to_its_record(tmp_path):
    """The excerpt is the inventory's own text.

    Logic: an uncut clean-UTF-8 excerpt hashes to the record's sha1 -- the
    CRLF file is the planted control a line-ending-translating reader fails.
    Every other record -- cut, BOM-led or lossy -- holds a prefix of the
    text after the BOM strip and the replacement.
    """
    big = "v = 1\n" * (CONTRACT_BOUNDS["lines"] + 5)
    files = {
        "a/plain.py": "x = 1\n",
        "a/crlf.py": b"x = 1\r\ny = 2\r\n",
        "a/big.py": big,
        "a/bom.py": b"\xef\xbb\xbfx = 1\n",
        "a/lossy.py": b"x = '\xe9'\n",
    }
    _repo, out = _scan(tmp_path, files)
    records = _capture(out)["captures"]
    for path in ("a/plain.py", "a/crlf.py"):
        record = records[path]
        assert record["decode"] == "utf-8" and record["excerpt_bound_hit"] is None
        assert _sha1_12(record["excerpt"]) == record["sha1"], path
    for path in ("a/big.py", "a/bom.py", "a/lossy.py"):
        raw = files[path] if isinstance(files[path], bytes) else files[path].encode()
        decoded = raw.decode("utf-8", errors="replace")
        # the one leading U+FEFF a BOM-led file loses before any reading
        decoded = decoded[1:] if decoded.startswith("﻿") else decoded
        assert decoded.startswith(records[path]["excerpt"]), path
        assert records[path]["excerpt"], path
    assert records["a/big.py"]["excerpt_bound_hit"] == "lines"
    assert records["a/bom.py"]["decode"] == "utf-8-bom"
    assert records["a/lossy.py"]["decode"] == "lossy"


def test_a_files_encoding_is_recorded_and_never_read_as_having_no_words(tmp_path):
    """Decode honesty.

    Logic: a UTF-16 file decodes lossy, with its replacement count, and is
    unread, never "none". A BOM-led shell script decodes utf-8-bom and its
    first comment line is read once the BOM is stripped.
    """
    files = {"enc/wide.py": '"""Wide doc."""\nx = 1\n'.encode("utf-16"),
             "enc/start.sh": b"\xef\xbb\xbf# Starts the service.\necho hi\n"}
    _repo, out = _scan(tmp_path, files)
    records = _capture(out)["captures"]
    wide = records["enc/wide.py"]
    assert wide["decode"] == "lossy" and wide["leading_words_state"] == "unread"
    assert isinstance(wide.get("replacements"), int) and wide["replacements"] > 0
    assert "leading_words" not in wide
    start = records["enc/start.sh"]
    assert start["decode"] == "utf-8-bom"
    assert start["leading_words_state"] == "found"
    assert start["leading_words"] == "Starts the service."


def test_no_exported_page_carries_an_excerpt_the_task_or_the_instruction_page(
        tmp_path):
    """What the run keeps never travels.

    Logic: a run holding a capture with a marked excerpt, the lane's task
    written by its own writer, and the instruction page and readme with their
    own marks, is exported by every export writer -- the standalone page and
    the code-library export. No mark may appear in either payload, and each
    payload must carry the unit, so an empty export cannot pass.
    """
    excerpt_mark = "seamexcerptmarker17"
    files = {"app/main.py": '"""Starts the app."""\nx = 1\n# %s\n' % excerpt_mark}
    _repo, out = _scan(tmp_path, files)
    capture = _capture(out)
    assert excerpt_mark in capture["captures"]["app/main.py"]["excerpt"]
    task_path = explain_stage.write_task(_graph_of(out), capture, str(out))
    # the task fans out over one instruction file and one file per batch
    # of units, beside it under the same pending/ folder -- the excerpt
    # mark may land in any one of them, never only the returned path
    assert any(excerpt_mark in p.read_text(encoding="utf-8")
              for p in pathlib.Path(task_path).parent.glob("explain.*.md")), (
        "the excerpt mark is in none of this run's own task files")
    page_mark, readme_mark = "seampagemarker17", "seamreadmemarker17"
    (out / "pending" / "explain.page.txt").write_text(page_mark, encoding="utf-8")
    (out / "README.txt").write_text(readme_mark, encoding="utf-8")

    payloads = {
        "standalone page": standalone_page(str(out), as_export=True),
        "code-library export": json.dumps(codelib.build_codelib_export(out)),
    }
    for writer, payload in payloads.items():
        assert "app/main.py" in payload, writer + " carries no unit at all"
        for mark in (excerpt_mark, page_mark, readme_mark):
            assert mark not in payload, "%s carries %s" % (writer, mark)
