"""Near-duplicate unit clusters + drift. Deterministic: same input,
same output, every time. Clusters must carry file:line evidence."""
import textwrap

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.duplication import (
    build_duplication, extract_snippet, jaccard, shingles, tokenize,
)


FN = textwrap.dedent("""\
    def render_invoice(rows, customer):
        total = 0
        html = ['<table class="invoice">']
        for row in rows:
            total += row.amount * row.qty
            html.append(f'<tr><td>{row.name}</td><td>{row.amount}</td></tr>')
        html.append(f'<tr class="total"><td>Total</td><td>{total}</td></tr>')
        html.append('</table>')
        return ''.join(html)
    """)

# a drifted copy: renamed vars, one extra feature — still the same unit
FN_DRIFTED = FN.replace("render_invoice", "render_receipt") \
               .replace("customer", "client") \
               .replace("</table>", "</table><!-- printed -->")

FN_DISTINCT = textwrap.dedent("""\
    class SessionStore:
        def __init__(self, ttl):
            self.ttl = ttl
            self.data = {}

        def get(self, key):
            entry = self.data.get(key)
            return entry if entry is not None else None
    """)


def unit(file, hook, **kw):
    return {"anchor": f"{file}::{hook}", "file": file, "hook": hook, **kw}


@pytest.fixture
def dup_repo(tmp_path):
    root = tmp_path / "repo"
    (root / "a").mkdir(parents=True)
    (root / "b").mkdir()
    (root / "a" / "invoice.py").write_text(FN, encoding="utf-8")
    (root / "b" / "receipt.py").write_text(FN_DRIFTED, encoding="utf-8")
    (root / "b" / "store.py").write_text(FN_DISTINCT, encoding="utf-8")
    return root


UNITS = [
    unit("a/invoice.py", "render_invoice"),
    unit("b/receipt.py", "render_receipt"),
    unit("b/store.py", "SessionStore"),
]


def test_tokenize_and_shingles_stable():
    toks = tokenize("def render(x):\n  return x + 1")
    assert toks == tokenize("def render(x):\n  return x + 1")
    s1 = shingles(toks, k=3)
    assert s1 and s1 == shingles(toks, k=3)


def test_jaccard_bounds():
    a, b = {1, 2, 3, 4}, {3, 4, 5, 6}
    assert jaccard(a, a) == 1.0
    assert jaccard(a, b) == pytest.approx(2 / 6)
    assert jaccard(a, set()) == 0.0


def test_extract_snippet_records_line(dup_repo):
    snip = extract_snippet(dup_repo, UNITS[0], window=60, stop_lines=None)
    assert snip is not None
    assert snip["line"] == 1
    assert "render_invoice" in snip["text"]


def test_extract_snippet_css_selector_hook(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    (root / "s.css").write_text(".card { color: red; }\n", encoding="utf-8")
    snip = extract_snippet(root, unit("s.css", ".card"), window=10,
                           stop_lines=None)
    assert snip["line"] == 1


def test_extract_snippet_stops_at_next_anchor(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    body = "def first():\n    a = 1\n    return a\n\ndef second():\n    b = 2\n    return b\n"
    (root / "two.py").write_text(body, encoding="utf-8")
    snip = extract_snippet(root, unit("two.py", "first"), window=60,
                           stop_lines=[5])          # 'second' anchors at line 5
    assert "second" not in snip["text"]


def test_missing_hook_is_unanchored(dup_repo):
    snip = extract_snippet(dup_repo, unit("a/invoice.py", "no_such_hook"),
                           window=60, stop_lines=None)
    assert snip is None


def test_descriptive_hooks_fall_back_to_identifier_tokens(dup_repo):
    # agents return composites, signatures, and prose as hooks — the
    # locator falls back to the longest identifier-ish tokens in the hook
    for hook in ("render_invoice(rows, customer) three-tier builder",
                 "renderThing / render_invoice / renderOther",
                 "def render_invoice(rows, customer)"):
        snip = extract_snippet(dup_repo, unit("a/invoice.py", hook),
                               window=60, stop_lines=None)
        assert snip is not None, hook
        assert snip["line"] == 1, hook
    # pure prose with no identifier present stays unanchored
    assert extract_snippet(dup_repo, unit("a/invoice.py",
                                          "op dispatch with branches"),
                           window=60, stop_lines=None) is None


def test_duplicates_cluster_with_drift(dup_repo):
    out = build_duplication(dup_repo, UNITS, ScanConfig())
    assert len(out["clusters"]) == 1
    c = out["clusters"][0]
    members = sorted(m["anchor"] for m in c["members"])
    assert members == ["a/invoice.py::render_invoice",
                       "b/receipt.py::render_receipt"]
    for m in c["members"]:
        assert m["line"] >= 1                        # file:line evidence
    assert 0.0 < c["mean_drift"] < 0.5               # drifted copy, not identical
    assert out["stats"]["duplication_rate"] == pytest.approx(2 / 3, abs=1e-3)


def test_identical_copies_have_zero_drift(tmp_path):
    root = tmp_path / "r"
    (root / "x").mkdir(parents=True)
    (root / "x" / "one.py").write_text(FN, encoding="utf-8")
    (root / "x" / "two.py").write_text(FN, encoding="utf-8")
    units = [unit("x/one.py", "render_invoice"),
             unit("x/two.py", "render_invoice")]
    out = build_duplication(root, units, ScanConfig())
    assert out["clusters"][0]["mean_drift"] == 0.0
    assert out["clusters"][0]["mean_similarity"] == 1.0


def test_distinct_units_do_not_cluster(dup_repo):
    out = build_duplication(dup_repo, [UNITS[0], UNITS[2]], ScanConfig())
    assert out["clusters"] == []
    assert out["stats"]["duplication_rate"] == 0.0


def test_threshold_knob(dup_repo):
    cfg = ScanConfig()
    cfg.dup_threshold = 0.99                        # drifted copy no longer passes
    out = build_duplication(dup_repo, UNITS, cfg)
    assert out["clusters"] == []


def test_unanchored_and_short_reported_not_clustered(dup_repo, tmp_path):
    units = UNITS + [unit("a/invoice.py", "ghost_hook")]
    out = build_duplication(dup_repo, units, ScanConfig())
    assert "a/invoice.py::ghost_hook" in out["unanchored"]
    clustered = {m["anchor"] for c in out["clusters"] for m in c["members"]}
    assert "a/invoice.py::ghost_hook" not in clustered
    # rate denominator = units with usable snippets, honestly reported
    assert out["stats"]["units_with_snippets"] == 3


def test_deterministic(dup_repo):
    a = build_duplication(dup_repo, UNITS, ScanConfig())
    b = build_duplication(dup_repo, UNITS, ScanConfig())
    assert a == b


def test_stats_reconcile_across_exclusion_buckets(dup_repo):
    # With one exclusion bucket (same_site, say) unrendered, a reader
    # re-summing the surfaced parts gets a total that disagrees with the
    # stated one. The producer-side law: every surfaced count
    # re-sums from its parts, always — all three buckets at once here.
    (dup_repo / "t.py").write_text("X = 1\n", encoding="utf-8")
    units = UNITS + [
        unit("a/invoice.py", "ghost_hook"),                 # -> unanchored
        unit("a/invoice.py", "the invoice renderer loop"),  # -> same_site
        unit("t.py", "X"),                                  # -> too_short
    ]
    out = build_duplication(dup_repo, units, ScanConfig())
    s = out["stats"]
    assert out["same_site"] == ["a/invoice.py::the invoice renderer loop"]
    assert out["too_short"] == ["t.py::X"]
    assert s["units_total"] == (s["units_with_snippets"]
                                + len(out["unanchored"])
                                + len(out["too_short"])
                                + len(out["same_site"]))


def test_reconcile_stats_raises_on_self_contradiction():
    # the producer refuses to emit an artifact whose headline count cannot
    # be re-summed from its own parts — a contradictory count can never be
    # emitted at all
    from ambitgraph.duplication import reconcile_stats
    good = {"unanchored": ["a"], "too_short": [], "same_site": ["b"],
            "stats": {"units_total": 5, "units_with_snippets": 3}}
    reconcile_stats(good)                        # 5 == 3+1+0+1 — no raise
    bad = {"unanchored": ["a"], "too_short": [], "same_site": [],
           "stats": {"units_total": 5, "units_with_snippets": 3}}
    with pytest.raises(ValueError):
        reconcile_stats(bad)


def test_common_shingle_cap_is_logged(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    units = []
    boiler = "def handler(req):\n    return respond(req, ok=True)\n"
    for i in range(5):
        (root / f"h{i}.py").write_text(boiler.replace("handler", f"handler{i}"),
                                       encoding="utf-8")
        units.append(unit(f"h{i}.py", f"handler{i}"))
    cfg = ScanConfig()
    cfg.dup_max_posting = 2                          # force the cap to bite
    out = build_duplication(root, units, cfg)
    assert out["stats"]["capped_shingles"] > 0       # never a silent cap


# ── wrapper residue: a LANDED consolidation ─────────────────────────────────
# leaves N pure-wrapper files that honestly re-cluster at sim 1.0 forever,
# polluting the queue and inviting a nonsense wrapper-of-wrapper merge.

def _wrapper_repo(tmp_path, extra_b=b""):
    root = tmp_path / "repo"
    d = root / "web"
    d.mkdir(parents=True)
    inc = b'<%@ include file="/WEB-INF/merged/ambit-shared-dupR4.jspf" %>\n'
    (d / "a.jsp").write_bytes(
        b'<%@ page pageEncoding="UTF-8" %>\n<%-- wrapper --%>\n' + inc)
    (d / "b.jsp").write_bytes(inc + extra_b)
    return root


def test_pure_wrapper_cluster_is_annotated_as_residue(tmp_path):
    from ambitgraph.duplication import build_duplication
    root = _wrapper_repo(tmp_path)
    units = [{"file": "web/a.jsp", "anchor": "web/a.jsp::whole file",
              "hook": "include"},
             {"file": "web/b.jsp", "anchor": "web/b.jsp::whole file",
              "hook": "include"}]
    dup = build_duplication(root, units, ScanConfig())
    res = [c for c in dup["clusters"] if c.get("residue_of")]
    assert res, "the pure-wrapper cluster must carry residue_of"
    assert res[0]["residue_of"].endswith("ambit-shared-dupR4.jspf")


def test_wrapper_plus_real_content_is_NOT_residue(tmp_path):
    # a page with real content that also includes the shared fragment can
    # carry REAL duplication — marking it residue would hide findings
    from ambitgraph.duplication import build_duplication
    body = (b"<div>real content the pages share</div>\n" * 4)
    root = _wrapper_repo(tmp_path, extra_b=body)
    (root / "web" / "a.jsp").write_bytes(
        (root / "web" / "a.jsp").read_bytes() + body)
    units = [{"file": "web/a.jsp", "anchor": "web/a.jsp::whole file",
              "hook": "include"},
             {"file": "web/b.jsp", "anchor": "web/b.jsp::whole file",
              "hook": "include"}]
    dup = build_duplication(root, units, ScanConfig())
    assert all(not c.get("residue_of") for c in dup["clusters"])


def test_wrapper_with_differing_secondary_includes_is_NOT_residue(tmp_path):
    # Stripping ALL directives blinds purity to page-specific SECOND
    # includes — two wrappers pulling DIFFERENT secondary fragments are
    # not interchangeable residue, even when their token profiles are
    # similar enough to cluster
    from ambitgraph.duplication import build_duplication
    root = tmp_path / "repo"
    d = root / "web"
    d.mkdir(parents=True)
    shared = b'<%@ include file="/WEB-INF/merged/ambit-shared-dupR4.jspf" %>\n'
    (d / "a.jsp").write_bytes(
        shared
        + b'<%@ include file="/WEB-INF/headers/billing-header.jspf" %>\n')
    (d / "b.jsp").write_bytes(
        shared
        + b'<%@ include file="/WEB-INF/headers/orders-header.jspf" %>\n')
    units = [{"file": "web/a.jsp", "anchor": "web/a.jsp::whole file",
              "hook": "include"},
             {"file": "web/b.jsp", "anchor": "web/b.jsp::whole file",
              "hook": "include"}]
    dup = build_duplication(root, units, ScanConfig())
    assert dup["clusters"], "fixture must actually cluster (non-vacuous)"
    assert all(not c.get("residue_of") for c in dup["clusters"])
