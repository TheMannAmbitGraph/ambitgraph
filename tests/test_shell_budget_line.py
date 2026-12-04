"""The spend meter's last traces stay gone: the portal module carries no
spent-key code, and the shell carries neither the vs-spent class nor its
caveat.

The engine's own cost-honesty subsystem (meter.json, portal.spend,
estimate_cost — the modeled band before any LLM run) is UNRELATED;
these pins say nothing about it.
"""
import ambitgraph.shell as shell_mod


def test_the_reader_drops_a_spent_key_the_export_still_carries():
    # The guard is the module carrying no spent CODE at all — checked at the
    # AST level, not by substring, because a comment SAYING the key is read
    # no more would match a substring grep (grep matches the prose about the
    # code).
    import ast
    import ambitgraph.portal as portal_mod
    tree = ast.parse(open(portal_mod.__file__, encoding="utf-8").read())
    spent_literals = [n for n in ast.walk(tree)
                      if isinstance(n, ast.Constant) and n.value == "spent"]
    assert not spent_literals, "portal.py still carries spent-key code"


def test_the_class_is_gone_from_the_module():
    assert not hasattr(shell_mod, "_budget_vs_spent")
    assert not hasattr(shell_mod, "_SPEND_CAVEAT")
