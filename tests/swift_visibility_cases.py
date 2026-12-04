"""SWIFT VISIBILITY -- the control set, DEFAULTS FIRST. A LEAF: imports nothing.

WHY DEFAULTS FIRST: most Swift declarations omit an
access modifier, so THE DEFAULT RULE IS THE FIELD'S MAIN CLAIM AND NOT ITS EDGE.
A control set that leads with `public`/`private` and treats the omitted case as
one more row would be testing the minority and calling it coverage.

THE PRECEDENT THIS FOLLOWS, read from the engine rather than invented.
`_java_visibility(mods, enclosing_kind=None)` is DECLARED-with-the-language's-
default-filled-in, and it is CONTEXT-AWARE: its docstring names one
carve-out where "none of the three explicit keywords is present AND the
declaration sits directly inside an `interface` body", because Java's own
default for an interface member is implicitly public. Java has that one
carve-out.

SWIFT HAS MORE THAN ONE. That is the whole reason this file exists. Every case
below is a context in which the ABSENCE of a modifier means something different.

==============================
CONFIDENCE IS MARKED PER CASE, and that is deliberate
==============================
These expectations come from the language's rules, not from a measurement. A
control whose expected value cannot be defended is a second opinion wearing a
guard's clothes -- so each case carries HOW IT WOULD BE FALSIFIED, and the ones
less confident say so instead of hiding in the list. A corpus measurement
says which contexts actually OCCUR and at what scale; a context that never
occurs is not thereby correct, but it is a different risk.

Each case is (name, source, expected_visibility, confidence, why/how-falsified).
"""

# =========================================================================
# PART 1 -- THE DEFAULT'S CONTEXTS. The majority of rows live here.
# =========================================================================
DEFAULT_CASES = [
    ("D1 top-level declaration, no modifier",
     "func f() {}\n",
     "internal", "high",
     "Swift's language-wide default is internal. Falsified if the corpus shows "
     "top-level undecorated declarations that behave otherwise."),

    ("D2 type member, no modifier, type is internal",
     "struct S {\n    func f() {}\n}\n",
     "internal", "high",
     "The member inherits the language default, not the type's declaration. "
     "Falsified by a member defaulting to something else inside a plain type."),

    ("D3 PROTOCOL REQUIREMENT -- a modifier is ILLEGAL here",
     "public protocol P {\n    func f()\n}\n",
     "public", "high",
     "A protocol's requirements take the PROTOCOL's access level, and Swift "
     "does not permit an access modifier on a requirement at all. So the "
     "absence of a modifier is not a default being applied -- it is the only "
     "legal form. THIS INTERACTS WITH THE REQUIREMENT RECOGNIZER: the census "
     "counts 96 requirements, and every one of them lands in this case."),

    ("D4 protocol requirement in an INTERNAL protocol",
     "protocol P {\n    var x: Int { get }\n}\n",
     "internal", "high",
     "Same rule, protocol undecorated: requirement takes the protocol's level, "
     "which is itself the default."),

    ("D5 ENUM CASE -- a modifier is ILLEGAL here too",
     "public enum E {\n    case a\n}\n",
     "public", "high",
     "Cases always carry the enum's access level and cannot be decorated."),

    ("D6 member of a PRIVATE type",
     "private struct S {\n    func f() {}\n}\n",
     "internal", "RULED",
     "RULED declared-with-default-filled. Swift caps a member's EFFECTIVE "
     "access at its enclosing type's; THIS FIELD DOES NOT REPORT THAT. The "
     "member declares nothing, so the language default is the answer. The "
     "enclosing type's own row carries its visibility, so a consumer wanting "
     "effective access computes min-over-the-enclosure-chain FROM THE ROWS -- "
     "ROWS COMPOSE, CAPPED VALUES DO NOT DECOMPOSE."),

    ("D7 member of a FILEPRIVATE type",
     "fileprivate class C {\n    func f() {}\n}\n",
     "internal", "RULED",
     "Same rule as D6, one level up: the member declares nothing, so the "
     "language default is what the field reports."),

    ("D8 extension member, extension carries a level",
     "public extension S {\n    func f() {}\n}\n",
     "public", "high",
     "An access modifier on an extension supplies the DEFAULT for its members. "
     "This is the case where a modifier that is not on the declaration still "
     "determines the declaration's answer."),

    ("D9 extension member, extension carries no level",
     "extension S {\n    func f() {}\n}\n",
     "internal", "high",
     "No extension-level default to inherit, so the language default applies."),

    ("D10 `private` at FILE SCOPE",
     "private func f() {}\n",
     "private", "RULED",
     "RULED: the field reports the WRITTEN TOKEN. At file scope Swift gives "
     "this keyword fileprivate's scope -- that is language semantics, not this "
     "field's job to interpret. This was the case where the two readings "
     "visibly differ, which is why it was worth asking rather than assuming."),
]

# =========================================================================
# PART 2 -- THE EXPLICIT LEVELS. The minority, and the easy half.
# =========================================================================
EXPLICIT_CASES = [
    ("E1 open", "open class C {}\n", "open", "high",
     "Swift's widest level: public plus subclassable/overridable outside the "
     "module. It is a DISTINCT level and must not collapse into public."),
    ("E2 public", "public struct S {}\n", "public", "high", "unambiguous"),
    ("E3 package", "package func f() {}\n", "package", "MEDIUM -- verify",
     "Added in Swift 5.9. Present in the language; whether it appears in this "
     "corpus is a separate question the measurement answers."),
    ("E4 internal, written explicitly",
     "internal func f() {}\n", "internal", "high",
     "The default, WRITTEN. Must produce the same answer as D1 -- and that "
     "equality is itself the control: if written-internal and omitted-modifier "
     "disagree, one of the two paths is wrong."),
    ("E5 fileprivate", "fileprivate var x = 1\n", "fileprivate", "high",
     "unambiguous"),
    ("E6 private", "private let y = 2\n", "private", "high", "unambiguous"),
    ("E7 modifier NOT at the start of the head",
     "@objc public final class C {}\n", "public", "high",
     "Attributes and other keywords precede the access modifier. A rule that "
     "reads only the first token of the head returns the wrong answer here, and "
     "this is the shape that breaks a naive implementation."),
    ("E8 a setter-only modifier must not be read as the declaration's",
     "public private(set) var x = 1\n", "public", "high",
     "`private(set)` restricts the SETTER; the property is public. A rule that "
     "matches the word `private` anywhere in the head answers `private` and is "
     "wrong on a real and common Swift idiom."),
]

# =========================================================================
# THE QUESTION, ASKED AND ANSWERED
# =========================================================================
OPEN_QUESTION = """
DECLARED OR EFFECTIVE? ANSWER: DECLARED-WITH-THE-DEFAULT-FILLED.

The reasoning, strongest first:
  1. INFORMATION DIRECTION -- declared preserves what effective destroys.
     The enclosing type's row already carries its own visibility, so a
     consumer wanting effective access computes min-over-the-enclosure-
     chain from the rows. Under EFFECTIVE the declared token is lost and
     nothing downstream can recover that the author wrote nothing at all.
  2. FORMAT CONSISTENCY -- the field already means declared-with-default
     in Java. One field with two per-language semantics is a format whose
     meaning varies by row.
  3. MECHANISM SIZE -- effective is a transitive computation over
     arbitrary nesting; declared is a local read. E7 and E8 are hard
     enough at local scope.

SUPERSEDED BELOW, kept because the question was worth asking:

The Java precedent is DECLARED-with-the-language-default-filled-in: it reads a
modifier string and fills in `package` when none of the three appears. It does
NOT compute effective access -- a public method of a package-private class still
reports `public`.

Following that precedent, Swift's row should report the DECLARED level (with the
default filled in), and a `func` inside a `private struct` should read `internal`
rather than `private`.

D6/D7 DELIBERATELY EXPECT THE OPPOSITE, so the question is visible as
a failing control rather than invisible as an assumption. Whichever way it is
decided, the two cases must move together with the rule -- and E4 (written vs
omitted internal) is what proves the default path and the explicit path agree.

WHAT IS NOT IN DOUBT: D3, D4 and D5. A protocol requirement and an enum case
cannot carry a modifier at all, so there is no declared-vs-effective tension --
the enclosing declaration's level IS the answer under either reading. Those three
are the ones the census's 96 requirements land in, and they are safe to build on
before the question is decided.
"""
