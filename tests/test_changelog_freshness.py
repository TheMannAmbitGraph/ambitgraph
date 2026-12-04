"""CHANGELOG freshness — the doc-freshness law, made mechanical.

A doc-freshness law applied only by hand goes stale again, because nothing
enforces it. A full changelog is the
one file a reader is entitled to read ALONE and learn everything that
shipped; a command that exists in the product but appears nowhere in the
changelog is a silent gap in that promise.

The rule: every command a user can type — walked out
of the REAL argparse tree, never a regex over source or help text, so a
new subcommand cannot dodge the law — is named in the changelog as the
exact phrase a reader would search for (`ambit estimate`,
`ambit gate check`, ...).

This file pins the walker and the checker that rule runs on, and the count
of Java gaps the changelog's disclosure bullet is held to. The guards that
read the full changelog itself run where that changelog is kept: the
published copy carries a short CHANGELOG.md that points at the release
listing, so they are not part of this suite.

This guard says nothing about whether a claim is TRUE — no test can. It
says only that nothing shipped in silence. Truth stays the reviewer's job.
"""
import argparse

from ambitgraph.cli import build_parser


def _commands(parser: argparse.ArgumentParser, prefix: str = "ambit") -> list:
    """Every typeable command phrase in the parser tree, depth-first.

    Sub-PARSERS only. A positional with `choices` (harvest's stage names,
    mds's single action) is an argument, not a command, and documenting
    each one would be noise the law does not need.
    """
    out = []
    for act in parser._actions:
        if not isinstance(act, argparse._SubParsersAction):
            continue
        for name, sub in act.choices.items():
            phrase = f"{prefix} {name}"
            out.append(phrase)
            out.extend(_commands(sub, phrase))
    return out


def _undocumented(text: str, phrases) -> list:
    return [p for p in phrases if p not in text]


def test_the_checker_actually_catches_a_stale_changelog():
    # the guard's own self-test: a changelog missing one command must FAIL
    # the check, and a complete one must pass — otherwise a green here
    # would be vacuous.
    phrases = ["ambit scan", "ambit gate", "ambit gate check"]
    complete = "runs `ambit scan`, `ambit gate` and `ambit gate check`."
    assert _undocumented(complete, phrases) == []
    stale = "runs `ambit scan` and `ambit gate`."
    assert _undocumented(stale, phrases) == ["ambit gate check"]


def test_parser_walk_finds_the_nested_gate_commands():
    # pins the walker itself: if a refactor ever flattened the tree or the
    # walk stopped recursing, the law above would silently cover less.
    found = _commands(build_parser())
    assert "ambit gate" in found
    assert "ambit gate serve" in found and "ambit gate check" in found
    # ...and does NOT mistake a choices-positional for a command
    assert "ambit harvest extract" not in found
    assert "ambit mds apply" not in found


def test_four_java_gap_sentences_ship():
    """The changelog's Java-gap disclosure bullet counts "the four gaps
    that remain", one per static BLIND_SENTENCES sentence opening
    "A Java ". The count is a product fact and is pinned here, where the
    product is: adding or dropping a Java gap sentence fails this line
    and calls for the bullet to be recounted with it."""
    from ambitgraph import symbols as sym

    shipped = [s for s in sym.BLIND_SENTENCES if s.startswith("A Java ")]
    assert len(shipped) == 4
