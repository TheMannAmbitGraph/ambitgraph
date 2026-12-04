"""results/object_schema.json for TypeScript and JavaScript -- what a class, an
interface or an object type is made of.

A Python class row already carries its fields with their types and its methods.
This suite pins the same row for the objects a TypeScript or JavaScript file
declares: a class, an interface, and a type alias whose right-hand side is an
object type. Each test reads the artifact the scan writes, never the reader
behind it, so the seam under test is the one the page consumes.

What a row of each kind carries is decided by what the language can declare. A
key the language cannot express for that kind is ABSENT, never an empty value:
an interface has no decorators and is never abstract, so its row says nothing
about either. The relations a Python row gains from the whole run -- resolved
bases, subclasses, composition -- are not measured for these languages, so
they are absent too, and the artifact says which languages they were measured
for.
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from ambitgraph import objects
from ambitgraph import symbols as sym
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory

import _samples  # tests/_samples.py

#: This repository's root, for the population pins that read its fixtures.
REPO_ROOT = Path(__file__).resolve().parents[1]

#: The repository's own TypeScript and JavaScript fixtures, the whole fixtures folder with its samples under their
#: real names.
FIXTURES = _samples.every_family()

TYPES_TS = '''export interface User {
  id: string;
  name?: string;
  address: { city: string; zip?: number };
  tags: Array<
    string
  >;
  status:
    | "active" // the default
    | "banned";
  greet(other: User): string;
  prompt?(): Promise<void>;
  cb: (x: number) => Map<string, Array<() => void>>;
}

interface Admin extends User, Auditable<User> {
  level: number
  readonly since: Date
}

export interface Callable {
  (x: number): string;
  new (y: string): Callable;
  label: string;
}

export interface Forms {
  "a-b": string,
  0: boolean,
  [Symbol.iterator](): Iterator<number>;
  map<U>(fn: (t: number) => U): U[];
  [key: string]: unknown;
}

declare global {
  interface Window {
    ambient: string;
  }
}
'''

SHAPES_TS = '''export type Point = {
  x: number;
  y: number
};

type Box<T = {}> = { value: T, label?: string };

type Props = BaseProps & Partial<Other> & {
  extra: boolean;
};

type Either = { a: string } | { b: number };
type Wrapped = Partial<{ c: string }>;
type Keys = { [K in Names]: number };
type Dict = { [key: string]: number };
type Fn = (x: { a: number }) => void;
type ID = string;
'''

SERVICE_TS = '''export abstract class Store<T> extends Base<{ x: number }> implements Saver, Loader<T> {
  static count = 0;
  private readonly items: Map<string, T> = new Map();
  protected label?: string;
  public debounce!: () => void;
  name = "store";
  untyped;
  onToggle = () => {
    this.count += 1;
  };
  constructor(private readonly db: Db, public name2: string, plain: number) {
    super();
  }
  get size(): number {
    return this.items.size;
  }
  set size(value: number) {}
  load(id: string): T;
  load(id: number): T;
  load(id: any): T {
    return this.items.get(id);
  }
  abstract save(item: T): void;
  [key: string]: any;
  static {
    Store.count = 1;
  }
}
'''

LEGACY_JS = '''class Widget extends Base {
  count = 0;
  #secret = 1;
  static create() {
    return new Widget();
  }
  render() {
    const pattern = "{";
    return pattern;
  }
}
'''

PANEL_TS = '''@Component({
  selector: "x",
})
@Injectable()
export class Panel {
  @Input() title: string;
  @Output()
  changed = new Emitter();
}
'''

# A regular expression literal holding an unmatched brace: the class body around
# it cannot be balanced, while the interface after it still can.
BROKEN_TS = '''export class Bad {
  pattern = /\\{/;
  ok: string;
}

export interface Good {
  fine: number;
}
'''

# A declaration file's whole top level is ambient: nothing in it is the repo's own.
GLOBAL_DTS = '''interface Window { x: number }
export class Ghost { y = 1 }
'''

VALUES_TS = '''/** How a button is drawn. */
export type ButtonVariant = "primary" | "secondary" | 'ghost';

type Mixed =
  | 1
  | -2.5 // a negative step
  | true
  | 0x1F;

type Open = "a" | Other;
type Pattern = `x-${string}` | "y";
type Maybe = null | "a";

export enum Color {
  Red,
  Green = 2,
  Blue = "b", // the last
}

const enum Dir { Up, Down }
'''

# Field values whose generic arguments hold commas: a value is an expression,
# where `<` is not a bracket, so only a semicolon or a finished line ends it.
GENERIC_INIT_TS = '''export class Registry {
  private items = new Map<string, number>();
  cache = new WeakMap<
    Key,
    { a: number }
  >();
  actions = {} as Record<ActionName, Action>;
  wrap = <T extends unknown[], R>(fn: (...args: T) => R) => fn;
  ready: boolean;
}
'''

# Shapes that end a member in the wrong place unless the reader knows where a
# string, a body and a line really end.
HARD_TS = '''export class Styled {
  static styles = `
    :host { display: block; }
  `;
  count = 0;
  render() { return 1; }
}

export class Allman {
  load(): string
  {
    const x = 1;
    return "a";
  }
  other = 2;
}

export class NoSemis {
  id = nextId++
  pattern = /abc/
  name = ""
}

@Outer()
@Component<Props>({ name: "x" })
export class Comp {}

export enum Flags {
  None = 0,
  A = 1 << 0,
  B = 1 << 1,
}

type Paren = ({ x: number });
type Big = 1n | 2n;
type Gap = "a  b" | 'c';
type Holes = '${x}' | "y";
type Nums = -1 | .5 | 0b101 | 1_000;
'''

PY_MODEL = '''class Plain:
    x: int = 0
'''

# Every shape a Python object row carries: annotated and plain fields, public,
# private and abstract methods, a decorator, a base resolved in the same file, a
# field holding a known class, and a record built twice and read twice.
PY_SHAPES = '''import abc
from dataclasses import dataclass


class Base(abc.ABC):
    """A base."""
    label: str = ""
    count = 0

    @abc.abstractmethod
    def run(self):
        raise NotImplementedError

    def _hidden(self):
        return None


@dataclass
class Child(Base):
    items: list[Base]
    other: "Base | None" = None

    def run(self):
        return {"a": 1, "b": 2}

    def build(self):
        return {"a": 3, "b": 4}


def read(row):
    return row["a"], row["b"]


def read_again(row):
    return row["a"] + row["b"]
'''

#: Every file of the TypeScript repository, by its path in that repository.
TS_REPO = {
    "src/types.ts": TYPES_TS,
    "src/shapes.ts": SHAPES_TS,
    "src/service.ts": SERVICE_TS,
    "src/legacy.js": LEGACY_JS,
    "src/panel.ts": PANEL_TS,
    "src/broken.ts": BROKEN_TS,
    "src/global.d.ts": GLOBAL_DTS,
    "src/values.ts": VALUES_TS,
    "src/registry.ts": GENERIC_INIT_TS,
    "src/hard.ts": HARD_TS,
    "app/model.py": PY_MODEL,
}


def _build(root):
    """The object-schema artifact for one repository on disk.

    @param root: the repository's root folder (Path)
    @return: the artifact (dict)
    """
    cfg = ScanConfig()
    inventory = build_inventory(root, cfg)
    return objects.build_object_schema_artifact(
        root, inventory["manifest"], cfg, generated_at="2026-01-01T00:00:00Z")


def _write_repo(tmp_path, files):
    """Write a repository's files under a fresh root.

    @param tmp_path: pytest's temporary folder (Path)
    @param files: the file text by its path in the repository (dict)
    @return: the repository's root (Path)
    """
    root = tmp_path / "repo"
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _ts_artifact(tmp_path):
    """The object-schema artifact for the TypeScript repository above."""
    return _build(_write_repo(tmp_path, TS_REPO))


def _row(artifact, name):
    """The one object row with this name, refusing zero or several."""
    rows = [row for row in artifact["objects"] if row["name"] == name]
    assert len(rows) == 1, f"{len(rows)} rows named {name!r}"
    return rows[0]


def _line(source, needle):
    """The 1-based line a needle sits on, refusing a needle that is not unique."""
    assert source.count(needle) == 1, f"{needle!r} is not unique"
    return source[:source.index(needle)].count("\n") + 1


def _field(source, name, type_text, needle, optional=False,
           visibility="module"):
    """One expected TypeScript/JavaScript field entry, its line read off a needle."""
    return {"name": name, "type": type_text, "line": _line(source, needle),
            "optional": optional, "visibility": visibility}


def _method(source, name, signature, needle, optional=False,
            visibility="module"):
    """One expected TypeScript/JavaScript method entry, its line read off a needle."""
    return {"name": name, "def_line": _line(source, needle),
            "visibility": visibility, "optional": optional,
            "signature": signature}


# ---------------------------------------------------------------------------
# an interface's members
# ---------------------------------------------------------------------------

def test_an_interface_row_lists_every_member_with_its_type_and_optionality(tmp_path):
    """the whole row, so a member a narrowed reader drops changes it.

    A nested object type is ONE field, a type spread over several lines is read
    whole, and a comment inside a type is not part of it.
    """
    row = _row(_ts_artifact(tmp_path), "User")
    src = TYPES_TS
    assert row == {
        "unit": "src/types.ts", "name": "User", "kind": "interface",
        "def_line": _line(src, "export interface User"),
        "bases": [],
        "fields": [
            _field(src, "id", "string", "id: string"),
            _field(src, "name", "string", "name?: string", optional=True),
            _field(src, "address", "{ city: string; zip?: number }",
                   "address:"),
            _field(src, "tags", "Array< string >", "tags:"),
            _field(src, "status", '| "active" | "banned"', "status:"),
            _field(src, "cb", "(x: number) => Map<string, Array<() => void>>",
                   "cb:"),
        ],
        "methods": [
            _method(src, "greet", "greet(other: User): string", "greet("),
            _method(src, "prompt", "prompt?(): Promise<void>", "prompt?(",
                    optional=True),
        ]}


def test_an_interface_lists_what_it_extends_in_order_and_reads_members_without_semicolons(tmp_path):
    """a member ended by a line break alone is still one member."""
    row = _row(_ts_artifact(tmp_path), "Admin")
    src = TYPES_TS
    assert row["bases"] == ["User", "Auditable<User>"]
    assert row["fields"] == [
        _field(src, "level", "number", "level: number"),
        _field(src, "since", "Date", "readonly since"),
    ]
    assert row["methods"] == []


def test_quoted_numeric_and_computed_keys_and_a_generic_method_are_members(tmp_path):
    """every key form a member can be written with."""
    row = _row(_ts_artifact(tmp_path), "Forms")
    src = TYPES_TS
    assert row["fields"] == [
        _field(src, "a-b", "string", '"a-b"'),
        _field(src, "0", "boolean", "0: boolean"),
    ]
    assert row["methods"] == [
        _method(src, "[Symbol.iterator]",
                "[Symbol.iterator](): Iterator<number>", "[Symbol.iterator]"),
        _method(src, "map", "map<U>(fn: (t: number) => U): U[]", "map<U>"),
    ]


# ---------------------------------------------------------------------------
# type aliases
# ---------------------------------------------------------------------------

def test_an_object_type_alias_is_a_row_of_kind_type(tmp_path):
    """a type alias whose right-hand side is an object type."""
    row = _row(_ts_artifact(tmp_path), "Point")
    src = SHAPES_TS
    assert row == {
        "unit": "src/shapes.ts", "name": "Point", "kind": "type",
        "def_line": _line(src, "export type Point"),
        "bases": [],
        "fields": [_field(src, "x", "number", "x: number"),
                   _field(src, "y", "number", "y: number")],
        "methods": []}


def test_a_generic_alias_whose_default_holds_braces_still_finds_its_body(tmp_path):
    """the braces in `<T = {}>` are not the body."""
    row = _row(_ts_artifact(tmp_path), "Box")
    src = SHAPES_TS
    assert row["fields"] == [
        _field(src, "value", "T", "value: T"),
        _field(src, "label", "string", "label?: string", optional=True),
    ]


def test_an_intersection_alias_names_its_other_operands_as_bases(tmp_path):
    """`A & B & { ... }` is drawn as what it composes."""
    row = _row(_ts_artifact(tmp_path), "Props")
    assert row["bases"] == ["BaseProps", "Partial<Other>"]
    assert row["fields"] == [_field(SHAPES_TS, "extra", "boolean", "extra:")]


def test_aliases_that_are_not_object_types_get_no_row(tmp_path):
    """a union, a wrapped literal and a mapped type are counted
    elsewhere; a function type and a plain alias are not objects at all."""
    names = {row["name"] for row in _ts_artifact(tmp_path)["objects"]}
    assert not names & {"Either", "Wrapped", "Keys", "Fn", "ID"}


def test_an_object_type_holding_only_an_index_signature_is_still_a_row(tmp_path):
    """the row is present; its index signature is counted, not minted."""
    row = _row(_ts_artifact(tmp_path), "Dict")
    assert row["fields"] == [] and row["methods"] == []


# ---------------------------------------------------------------------------
# an alias made of literal values, and an enum
# ---------------------------------------------------------------------------

def test_a_union_of_literals_is_a_type_row_carrying_its_values_as_written(tmp_path):
    """what a value union is made of is its values, in source order.

    A string, a number of any spelling and a boolean are literals; a comment
    between them is not part of any value. Such a row declares no members and
    no bases, so it carries neither.
    """
    artifact = _ts_artifact(tmp_path)
    src = VALUES_TS
    assert _row(artifact, "ButtonVariant") == {
        "unit": "src/values.ts", "name": "ButtonVariant", "kind": "type",
        "def_line": _line(src, "export type ButtonVariant"),
        "values": ['"primary"', '"secondary"', "'ghost'"]}
    assert _row(artifact, "Mixed")["values"] == ["1", "-2.5", "true", "0x1F"]


def test_an_enum_is_a_row_carrying_its_members_as_written(tmp_path):
    """each member with its initializer, as the source writes it."""
    artifact = _ts_artifact(tmp_path)
    src = VALUES_TS
    assert _row(artifact, "Color") == {
        "unit": "src/values.ts", "name": "Color", "kind": "enum",
        "def_line": _line(src, "export enum Color"),
        "values": ["Red", "Green = 2", 'Blue = "b"']}
    assert _row(artifact, "Dir")["values"] == ["Up", "Down"]


def test_a_union_with_any_operand_that_is_not_a_literal_gets_no_row(tmp_path):
    """a type name, a template with a hole, or null is not a literal."""
    names = {row["name"] for row in _ts_artifact(tmp_path)["objects"]}
    assert not names & {"Open", "Pattern", "Maybe"}


def test_a_value_aliass_purpose_comment_rides_its_symbol_row():
    """the comment above an alias reaches the page through the alias's
    symbol row, which the object row joins by unit and line."""
    rows = sym.symbols_for_text(".ts", VALUES_TS)
    doc = {row["name"]: row.get("doc") for row in rows}["ButtonVariant"]
    assert "How a button is drawn." in (doc or "")


# ---------------------------------------------------------------------------
# classes
# ---------------------------------------------------------------------------

def test_a_typescript_class_row_lists_its_fields_and_methods_in_source_order(tmp_path):
    """the whole class row.

    A parameter property is a field at its parameter's line. An arrow-function
    field is a field. A getter and its setter, and each overload, are each a
    method entry of their own, and an accessor's signature keeps its `get` or
    `set`. What the class implements is not what it extends. A static block is
    not a member.
    """
    row = _row(_ts_artifact(tmp_path), "Store")
    src = SERVICE_TS
    assert row == {
        "unit": "src/service.ts", "name": "Store", "kind": "class",
        "def_line": _line(src, "export abstract class Store"),
        "bases": ["Base<{ x: number }>"],
        "implements": ["Saver", "Loader<T>"],
        "decorators": [],
        "abstract": True,
        "fields": [
            _field(src, "count", None, "static count"),
            _field(src, "items", "Map<string, T>", "private readonly items",
                   visibility="private"),
            _field(src, "label", "string", "protected label", optional=True,
                   visibility="protected"),
            _field(src, "debounce", "() => void", "public debounce",
                   visibility="public"),
            _field(src, "name", None, 'name = "store"'),
            _field(src, "untyped", None, "untyped;"),
            _field(src, "onToggle", None, "onToggle ="),
            _field(src, "db", "Db", "constructor(", visibility="private"),
            _field(src, "name2", "string", "constructor(",
                   visibility="public"),
        ],
        "methods": [
            _method(src, "constructor",
                    "constructor(private readonly db: Db, public name2: "
                    "string, plain: number)", "constructor("),
            _method(src, "size", "get size(): number", "get size"),
            _method(src, "size", "set size(value: number)", "set size"),
            _method(src, "load", "load(id: string): T", "load(id: string)"),
            _method(src, "load", "load(id: number): T", "load(id: number)"),
            _method(src, "load", "load(id: any): T", "load(id: any)"),
            _method(src, "save", "save(item: T): void", "abstract save"),
        ]}


def test_a_javascript_class_row_carries_untyped_fields_and_a_private_name(tmp_path):
    """a field with no annotation has no type rather than a guessed one."""
    row = _row(_ts_artifact(tmp_path), "Widget")
    src = LEGACY_JS
    assert row == {
        "unit": "src/legacy.js", "name": "Widget", "kind": "class",
        "def_line": _line(src, "class Widget"),
        "bases": ["Base"], "decorators": [], "abstract": False,
        "fields": [_field(src, "count", None, "count = 0"),
                   _field(src, "#secret", None, "#secret",
                          visibility="private")],
        "methods": [_method(src, "create", "create()", "static create"),
                    _method(src, "render", "render()", "render()")]}


def test_a_generic_type_argument_in_a_field_value_never_splits_the_field(tmp_path):
    """`new Map<K, V>()`, `{} as Record<K, V>` and a generic arrow are
    each ONE field: the comma between type arguments is not a member boundary."""
    row = _row(_ts_artifact(tmp_path), "Registry")
    src = GENERIC_INIT_TS
    assert row["fields"] == [
        _field(src, "items", None, "private items", visibility="private"),
        _field(src, "cache", None, "cache ="),
        _field(src, "actions", None, "actions ="),
        _field(src, "wrap", None, "wrap ="),
        _field(src, "ready", "boolean", "ready:"),
    ]
    assert row["methods"] == []


def test_what_a_class_implements_is_not_what_it_extends(tmp_path):
    """`implements` is its own key, absent when a class implements nothing,
    so a page never draws an implemented interface as a parent."""
    artifact = _ts_artifact(tmp_path)
    store = _row(artifact, "Store")
    assert store["bases"] == ["Base<{ x: number }>"]
    assert store["implements"] == ["Saver", "Loader<T>"]
    for name in ("Widget", "Panel", "User"):
        assert "implements" not in _row(artifact, name)


def test_a_multi_line_template_string_is_one_field_value(tmp_path):
    """a line break inside a string never ends the member it belongs to."""
    row = _row(_ts_artifact(tmp_path), "Styled")
    src = HARD_TS
    assert row["fields"] == [_field(src, "styles", None, "static styles"),
                             _field(src, "count", None, "count = 0")]
    assert row["methods"] == [_method(src, "render", "render()", "render()")]


def test_a_method_body_opening_on_the_next_line_is_still_its_body(tmp_path):
    """a return type followed by a body on its own line."""
    row = _row(_ts_artifact(tmp_path), "Allman")
    src = HARD_TS
    assert row["methods"] == [_method(src, "load", "load(): string", "load()")]
    assert row["fields"] == [_field(src, "other", None, "other = 2")]


def test_a_line_ending_in_an_increment_or_a_regular_expression_ends_its_member(tmp_path):
    """without semicolons, `x++` and `/abc/` end their lines' members."""
    row = _row(_ts_artifact(tmp_path), "NoSemis")
    src = HARD_TS
    assert row["fields"] == [_field(src, "id", None, "id = nextId++"),
                             _field(src, "pattern", None, "pattern ="),
                             _field(src, "name", None, 'name = ""')]


def test_a_decorator_with_type_arguments_is_read_with_every_one_above_it(tmp_path):
    """`@Component<Props>(...)` is a decorator like any other."""
    row = _row(_ts_artifact(tmp_path), "Comp")
    assert row["decorators"] == ["Outer()", 'Component<Props>({ name: "x" })']


def test_an_enum_value_holding_a_shift_keeps_its_neighbours_apart(tmp_path):
    """`<<` in a value is an operator, never a bracket."""
    row = _row(_ts_artifact(tmp_path), "Flags")
    assert row["values"] == ["None = 0", "A = 1 << 0", "B = 1 << 1"]


def test_an_object_type_in_parentheses_is_still_an_object_type(tmp_path):
    """`({ ... })` is the object type it encloses."""
    row = _row(_ts_artifact(tmp_path), "Paren")
    assert row["fields"] == [_field(HARD_TS, "x", "number", "x: number })")]
    assert row["bases"] == []


def test_literal_values_are_kept_exactly_as_written(tmp_path):
    """a big integer, a string's own spacing, a `${` that is not a hole,
    and every spelling of a number."""
    artifact = _ts_artifact(tmp_path)
    assert _row(artifact, "Big")["values"] == ["1n", "2n"]
    assert _row(artifact, "Gap")["values"] == ['"a  b"', "'c'"]
    assert _row(artifact, "Holes")["values"] == ["'${x}'", '"y"']
    assert _row(artifact, "Nums")["values"] == ["-1", ".5", "0b101", "1_000"]


def test_a_class_carries_its_decorators_as_written_and_a_decorated_member_is_still_a_field(tmp_path):
    """decorators above the class, in order, without their `@`."""
    row = _row(_ts_artifact(tmp_path), "Panel")
    src = PANEL_TS
    assert row["decorators"] == ['Component({ selector: "x", })',
                                 "Injectable()"]
    assert row["def_line"] == _line(src, "export class Panel")
    assert row["fields"] == [_field(src, "title", "string", "title:"),
                             _field(src, "changed", None, "changed =")]


def test_an_interface_or_type_row_says_nothing_about_decorators_or_abstractness(tmp_path):
    """a key the kind cannot express is absent, never empty."""
    artifact = _ts_artifact(tmp_path)
    for name in ("User", "Point"):
        row = _row(artifact, name)
        assert "decorators" not in row and "abstract" not in row


def test_a_typescript_row_carries_no_relation_the_run_did_not_measure(tmp_path):
    """resolved bases, subclasses and composition are absent, not empty."""
    relation_keys = {"bases_resolved", "bases_unresolved", "subclasses",
                     "depth", "holds", "overrides", "inherits", "adds",
                     "declines"}
    artifact = _ts_artifact(tmp_path)
    for name in ("User", "Point", "Store", "Widget"):
        assert not relation_keys & set(_row(artifact, name))


# ---------------------------------------------------------------------------
# what is counted rather than minted
# ---------------------------------------------------------------------------

def test_signatures_without_a_name_are_counted_by_class_never_minted(tmp_path):
    """every construct this reader leaves out is counted by class.

    Three index signatures (Forms, Dict, Store), one call and one construct
    signature (Callable), one mapped type (Keys), two aliases that hold an
    object type inside a union or a wrapper (Either, Wrapped), and one class
    body a regular expression left unbalanced (Bad).
    """
    artifact = _ts_artifact(tmp_path)
    blind = artifact["coverage"]["blind"]
    # only this reader's own counters, keyed by their js_ prefix
    js_blind = {key: count for key, count in blind.items()
                if key.startswith("js_")}
    assert js_blind == {"js_index_signature": 3, "js_call_signature": 1,
                        "js_construct_signature": 1, "js_mapped_type": 1,
                        "js_type_not_shaped": 2, "js_unbalanced_body": 1}
    assert _row(artifact, "Callable")["fields"] == [
        _field(TYPES_TS, "label", "string", "label: string")]


def test_an_unbalanced_body_loses_only_its_own_row(tmp_path):
    """the interface after the broken class is still read."""
    names = {row["name"] for row in _ts_artifact(tmp_path)["objects"]}
    assert "Bad" not in names and "Good" in names


# ---------------------------------------------------------------------------
# the declaration-file and ambient rules, shared with the symbol plane
# ---------------------------------------------------------------------------

def test_a_declaration_file_and_an_ambient_block_contribute_no_rows(tmp_path):
    """the same nothing the symbol plane reports for them."""
    artifact = _ts_artifact(tmp_path)
    units = {row["unit"] for row in artifact["objects"]}
    names = {row["name"] for row in artifact["objects"]}
    assert "src/global.d.ts" not in units
    assert "Window" not in names and "Ghost" not in names


# ---------------------------------------------------------------------------
# the coverage entry
# ---------------------------------------------------------------------------

def test_javascript_is_a_shaped_language_and_only_python_is_related(tmp_path):
    """which languages had members read, and which had relations."""
    coverage = _ts_artifact(tmp_path)["coverage"]
    assert coverage["languages_shaped"] == ["js", "py"]
    assert coverage["languages_related"] == ["py"]


def test_the_packages_block_counts_only_units_whose_relations_were_measured(tmp_path):
    """a package of TypeScript gets no row claiming zero inheritance."""
    packages = {row["name"] for row in _ts_artifact(tmp_path)["packages"]}
    assert packages == {"app"}


# ---------------------------------------------------------------------------
# the populations, pinned against a filter that shrinks them
# ---------------------------------------------------------------------------

#: One file per shaped language, each declaring an object with one member.
SPECIMENS = {
    "py": ("m.py", "class A:\n    x: int = 0\n"),
    "js": ("m.ts", "interface A {\n  x: number;\n}\n"),
}


def test_every_shaped_language_has_a_specimen_that_yields_members(tmp_path):
    """the specimens and the shaped
    languages are one set, and each specimen's row carries a member."""
    assert set(SPECIMENS) == set(objects.SHAPED_LANGS)
    for lang, (relative, text) in SPECIMENS.items():
        root = _write_repo(tmp_path / lang, {relative: text})
        rows = _build(root)["objects"]
        assert rows and rows[0]["fields"], lang


#: The fixture population, as fixed numbers: the TypeScript/JavaScript
#: units the inventory admits, and the class and
#: interface definitions the symbol plane records in them. Because they
#: are fixed, a filter that shrinks either is a red, not a quiet pass.
FIXTURE_JS_UNITS = 155
FIXTURE_JS_DECLARATIONS = 16

#: The two repos a DIFFERENT fixture family (the per-definition explain
#: pass) keeps under tests/fixtures/; this file's walk is measured over the
#: object-schema fixtures alone, so both are excluded from it rather than
#: folded into the counted population above.
_NON_OBJECT_SCHEMA_FIXTURE_DIRS = {"explain_defs_repo", "explain_page_repo"}


def _is_object_schema_fixture(path):
    """Whether PATH sits outside every fixture directory this file's walk
    does not measure.

    @param path: a path under FIXTURES (Path)
    @return: True when PATH belongs to the object-schema population (bool)
    """
    parts = path.relative_to(FIXTURES).parts
    return not _NON_OBJECT_SCHEMA_FIXTURE_DIRS & set(parts)


def _fixture_repo(tmp_path):
    """Every TypeScript/JavaScript fixture copied into one repository.

    @return: the repository root (Path)
    """
    files = {}
    for path in sorted(FIXTURES.rglob("*")):
        if (path.is_file() and sym.lang_for_ext(path.suffix.lower()) == "js"
                and _is_object_schema_fixture(path)):
            files[path.relative_to(FIXTURES).as_posix()] = path.read_text(
                encoding="utf-8", errors="replace")
    return _write_repo(tmp_path, files)


def _js_declarations(root):
    """The class and interface definitions the symbol plane records, per unit.

    @param root: the repository root (Path)
    @return: the units the inventory admits as JS, the set of
        (unit, line, name, kind) for every class or interface symbol row, and
        the same for every type and enum symbol row (tuple)
    """
    cfg = ScanConfig()
    manifest = build_inventory(root, cfg)["manifest"]
    units, declarations, aliases = [], set(), set()
    for entry in manifest:
        unit = entry["path"]
        extension = Path(unit).suffix.lower()
        if sym.lang_for_ext(extension) != "js":
            continue
        units.append(unit)
        text = (root / unit).read_text(encoding="utf-8", errors="replace")
        is_dts = unit.lower().endswith(".d.ts")
        for row in sym.symbols_for_text(extension, text, is_dts=is_dts):
            # identity and kind together, so a row of the wrong kind on the
            # right line is a mismatch rather than a match
            key = (unit, row["line"], row["name"], row["kind"])
            if row["kind"] in ("class", "interface"):
                declarations.add(key)
            elif row["kind"] in ("type", "enum"):
                aliases.add(key)
    return units, declarations, aliases


def test_the_fixture_population_is_the_fixed_one(tmp_path):
    """the population itself, so the bijection below is never vacuous."""
    units, declarations, _aliases = _js_declarations(_fixture_repo(tmp_path))
    assert (len(units), len(declarations)) == (FIXTURE_JS_UNITS,
                                               FIXTURE_JS_DECLARATIONS)


def test_every_class_and_interface_in_the_fixtures_has_exactly_one_object_row(tmp_path):
    """the symbol plane and the object plane name the same declarations.

    Every class or interface the symbol plane records has one object row at the
    same unit, line, name and kind, and every class or interface object row has
    its symbol row. Every type or enum object row has a symbol row of its kind
    on its line: an alias that is not an object has none, never a misplaced one.
    """
    root = _fixture_repo(tmp_path)
    _units, declarations, aliases = _js_declarations(root)
    # the JS family's object rows, keyed the way the symbol rows are
    rows = [(row["unit"], row["def_line"], row["name"], row["kind"])
            for row in _build(root)["objects"]
            if sym.lang_for_ext(Path(row["unit"]).suffix.lower()) == "js"]
    assert len(rows) == len(set(rows))
    assert {key for key in rows if key[3] in ("class", "interface")} \
        == declarations
    assert {key for key in rows if key[3] in ("type", "enum")} <= aliases


# ---------------------------------------------------------------------------
# what must not move
# ---------------------------------------------------------------------------

#: The digest of the Python object rows and packages the engine writes for the
#: repository's own Python fixtures and for PY_SHAPES, which holds the shapes
#: those fixtures lack. Reading the JS family must still move none of them, so a
#: change confined to the JS family leaves this digest as it is.
PY_ROWS_DIGEST = (
    "a784235e8cdc0bd5e736153cf55855098e6eb6b8e37520c60f310b9549b891e9")


def _python_rows_digest(tmp_path):
    """The sha256 of the Python rows and packages over the Python fixtures and
    PY_SHAPES.

    @return: the hex digest (str)
    """
    files = {}
    for path in sorted(FIXTURES.rglob("*.py")):
        if not _is_object_schema_fixture(path):
            continue
        files[path.relative_to(FIXTURES).as_posix()] = path.read_text(
            encoding="utf-8", errors="replace")
    files["shapes/models.py"] = PY_SHAPES
    artifact = _build(_write_repo(tmp_path, files))
    # rows and packages only: the coverage block also names the related
    # languages, a key the Python rows' own shape does not depend on
    payload = json.dumps([artifact["objects"], artifact["packages"]],
                         sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def test_the_python_rows_are_byte_identical_to_the_base(tmp_path):
    """Python's object rows and packages hash to the pinned digest."""
    assert _python_rows_digest(tmp_path) == PY_ROWS_DIGEST


def test_the_artifact_is_byte_identical_across_two_hash_seeds(tmp_path):
    """two processes with different hash seeds write the same bytes."""
    root = _write_repo(tmp_path, TS_REPO)
    script = (
        "import json, sys; sys.path.insert(0, r'" + str(REPO_ROOT) + "'); "
        "from pathlib import Path; "
        "from ambitgraph import objects; "
        "from ambitgraph.config import ScanConfig; "
        "from ambitgraph.inventory import build_inventory; "
        "root = Path(r'" + str(root) + "'); cfg = ScanConfig(); "
        "manifest = build_inventory(root, cfg)['manifest']; "
        "print(json.dumps(objects.build_object_schema_artifact("
        "root, manifest, cfg, generated_at='x')))"
    )
    outputs = []
    for seed in ("1", "999"):
        env = dict(os.environ)
        env["PYTHONHASHSEED"] = seed
        result = subprocess.run([sys.executable, "-c", script],
                                capture_output=True, text=True, env=env,
                                timeout=120)
        assert result.returncode == 0, result.stderr
        outputs.append(result.stdout)
    assert outputs[0] == outputs[1]
