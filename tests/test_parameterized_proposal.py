"""THE PROPOSAL GENERATOR, and every refusal that precedes it.

`plan_parameterized_merge` WRITES NOTHING. It takes a cluster the
alpha-equivalence detector puts on the `parameterizable` rung and produces
the artifact a human is asked to rule on:

  - ONE shared implementation, with each divergent free name lifted to an
    explicit keyword-only parameter (each divergent name is either passed
    as an argument or the plan is refused);
  - the FULL substitution table: per site, parameter -> that site's binding,
    with file:line evidence read out of that site's own module;
  - the per-site CALL SHAPE each member adopts — a shim generated from the
    SITE's own signature, never the medoid's, keeping the site's own
    docstring and its callers' keyword contract intact;
  - plain words saying what changes and what is proven, plus what is LOST
    (dropped comments and docstrings) — shown BEFORE the human rules,
    never discovered afterwards in a diff.

And it refuses, in plain words, when it cannot prove what it would need to.
Every refusal below is a separate fixture.
"""
import ast
import json

import pytest

from ambitgraph import parameterize as pz
from test_parameterized_wall import param_cluster, param_repo

MEDOID = "pkg/switch.py"
OTHER = "pkg/climate.py"


# ── the happy path: the proposal for a parameterizable cluster ─────────────

@pytest.fixture
def proposal(tmp_path):
    repo = param_repo(tmp_path)
    out = pz.plan_parameterized_merge(param_cluster(), repo)
    assert out["ok"], out.get("reason")
    return out


def test_the_substitution_table_names_every_site_with_file_line_evidence(
        proposal):
    assert len(proposal["parameters"]) == 1
    p = proposal["parameters"][0]
    assert p["kind"] == "name"
    assert p["point"] == "DemoSwitch"          # named by the MEDOID's binding
    assert p["carrier"] == "argument"          # the only carrier: an argument
    # the parameter name is mechanical: snake_case of the medoid's own
    # binding, no semantic guessing (a human may rename it during ratification)
    assert p["parameter"] == "demo_switch"
    cells = {b["file"]: b for b in p["bindings"]}
    assert set(cells) == {MEDOID, OTHER}
    assert cells[MEDOID]["binding"] == "DemoSwitch"
    assert cells[OTHER]["binding"] == "DemoClimate"
    # every cell is a REAL binding read out of that site's file, quoted with
    # its line — a cell the tool had to invent is a behavior it invented
    assert cells[OTHER]["evidence"] == \
        "pkg/climate.py:5: from .entity import DemoClimate"
    assert cells[MEDOID]["evidence"] == \
        "pkg/switch.py:5: from .entity import DemoSwitch"


def test_the_shared_unit_lifts_the_point_to_a_keyword_only_parameter(
        proposal):
    code = proposal["shared_code"]
    tree = ast.parse(code)
    fdef = [n for n in tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))][0]
    # keyword-only, never positional: an appended positional can be
    # filled by accident by a caller passing one extra positional argument
    assert [a.arg for a in fdef.args.kwonlyargs] == ["demo_switch"]
    assert fdef.kw_defaults == [None] if hasattr(fdef, "kw_defaults") \
        else fdef.args.kw_defaults == [None]
    assert all(a.arg != "demo_switch" for a in fdef.args.args)
    # the body references the PARAMETER, not the medoid's own binding
    assert "demo_switch(coordinator, entry)" in code
    assert "DemoSwitch(" not in code
    # and the shared unit carries the imports the portability gate proved
    assert "from .const import DOMAIN" in code
    assert "from plantkit.core import PlantCore" in code


def test_each_site_keeps_a_definition_that_delegates_with_its_own_binding(
        proposal):
    """These units are called BY NAME by a framework. Deleting the
    name from the site stops the integration loading, however good the
    shared implementation is. So the site keeps a def; it becomes a one-line
    delegation."""
    by_file = {e["file"]: e["replacement"] for e in proposal["edits"]}
    assert set(by_file) == {MEDOID, OTHER}
    for rel, binding, doc in ((MEDOID, "DemoSwitch", "switch"),
                              (OTHER, "DemoClimate", "climate")):
        shim = by_file[rel]
        assert ("from .ambit_shared_dup003 import async_start_platform as "
                "_ambit_async_start_platform") in shim
        assert f"demo_switch={binding}" in shim
        # the shim keeps the SITE's own docstring — the shared unit
        # inherits the medoid's, which is wrong for every other site
        assert f"Set up the demo {doc} platform." in shim
        # it forwards and returns; it adds no calls and no branches, so it is
        # invisible to the characterization trace
        assert "return await _ambit_async_start_platform(" in shim
        body = ast.parse(shim.split("\n\n\n")[-1]).body[0]
        assert len(body.body) == 2                    # docstring + return
    assert proposal["call_shapes"]


def test_the_shim_signature_comes_from_the_site_not_the_medoid(tmp_path):
    """Parameter names are BOUND names, so alpha-equivalence permits
    them to differ across sites. A keyword caller of the non-medoid site
    breaks if its signature is replaced by the medoid's."""
    repo = param_repo(tmp_path)
    other = repo / "pkg" / "climate.py"
    other.write_text(
        other.read_text(encoding="utf-8").replace("async_register_items",
                                                  "add_climate_entities"),
        encoding="utf-8", newline="\n")
    out = pz.plan_parameterized_merge(param_cluster(), repo)
    assert out["ok"], out.get("reason")
    shim = {e["file"]: e["replacement"] for e in out["edits"]}[OTHER]
    assert "add_climate_entities" in shim
    assert "async_register_items" not in shim


def test_the_proposal_discloses_what_consolidation_drops(tmp_path):
    """A comment present at one site and absent at the medoid is not
    in the output. Deleting a person's comment without telling them is the
    kind of small dishonesty that costs trust disproportionately."""
    repo = param_repo(tmp_path)
    other = repo / "pkg" / "climate.py"
    other.write_text(
        other.read_text(encoding="utf-8").replace(
            "    coordinator = core.data[DOMAIN]",
            "    # the climate coordinator is shared with the switch platform\n"
            "    coordinator = core.data[DOMAIN]"),
        encoding="utf-8", newline="\n")
    out = pz.plan_parameterized_merge(param_cluster(), repo)
    assert out["ok"], out.get("reason")
    dropped = [d for d in out["dropped"] if d["file"] == OTHER]
    kinds = {d["kind"] for d in dropped}
    assert "comment" in kinds, out["dropped"]
    assert "docstring" in kinds, out["dropped"]
    assert any("climate coordinator is shared" in d["text"] for d in dropped)
    assert "drops" in out["plain_words"] or "dropped" in out["plain_words"]


def test_the_plain_words_never_use_fear_or_overstatement(proposal):
    """Never "merged", never "deleted", never a bare "equivalent"."""
    words = proposal["plain_words"].lower()
    for banned in ("delete your code", "removed duplicate", "safe to merge",
                   "merged 2 copies", "refactored your"):
        assert banned not in words, banned
    assert "awaiting" in words or "ratif" in words
    # a parameter is a QUESTION, not a finding
    assert "proposed" in words or "proposes" in words


# ── the proposal is identified by CONTENT: a changed proposal stales a prior decision ──

def test_the_proposal_hash_covers_the_whole_proposal(tmp_path):
    repo = param_repo(tmp_path)
    a = pz.plan_parameterized_merge(param_cluster(), repo)
    b = pz.plan_parameterized_merge(param_cluster(), repo)
    assert a["proposal_sha256"] == b["proposal_sha256"]        # deterministic
    assert len(a["proposal_sha256"]) == 64

    site = repo / "pkg" / "climate.py"
    site.write_text(site.read_text(encoding="utf-8")
                    .replace("DemoClimate", "DemoLight"),
                    encoding="utf-8", newline="\n")
    c = pz.plan_parameterized_merge(param_cluster(), repo)
    assert c["ok"], c.get("reason")
    # a site's BINDING moved: the ratified table no longer describes the
    # code, so the hash MUST move with it
    assert c["proposal_sha256"] != a["proposal_sha256"]


def test_the_proposal_is_written_into_the_scan_out_dir(tmp_path, proposal):
    out = tmp_path / "scan"
    out.mkdir()
    written = pz.write_proposal(proposal, out)
    assert written["json"].parent == out / "parameterize-dup003"
    body = json.loads(written["json"].read_text(encoding="utf-8"))
    assert body["proposal_sha256"] == proposal["proposal_sha256"]
    md = written["md"].read_text(encoding="utf-8")
    assert "demo_switch" in md and "DemoClimate" in md
    assert proposal["proposal_sha256"] in md
    for p in written.values():
        assert "\r" not in p.read_bytes().decode("utf-8")


# ── the refusals ─────────────────────────────────────────────────────────

def _refuses(out, *words):
    assert not out["ok"], out
    reason = out["reason"]
    assert "Traceback" not in reason
    for w in words:
        assert w in reason.lower(), (w, reason)
    return reason


def test_refuses_a_cluster_that_is_not_on_the_parameterizable_rung(tmp_path):
    repo = param_repo(tmp_path)
    site = repo / "pkg" / "climate.py"
    site.write_text(site.read_text(encoding="utf-8").replace(
        "    async_register_items([entity])",
        "    async_register_items([entity])\n    await core.async_block()"),
        encoding="utf-8", newline="\n")
    _refuses(pz.plan_parameterized_merge(param_cluster(), repo),
             "drift")


def test_refuses_a_byte_identical_cluster_to_the_literal_path(tmp_path):
    repo = param_repo(tmp_path)
    (repo / "pkg" / "climate.py").write_text(
        (repo / "pkg" / "switch.py").read_text(encoding="utf-8"),
        encoding="utf-8", newline="\n")
    _refuses(pz.plan_parameterized_merge(param_cluster(), repo),
             "byte-identical", "literal")


def test_refuses_an_alpha_equivalent_cluster_with_no_points(tmp_path):
    """Identical after a bound-name renaming, zero free-name divergence:
    there is no difference for a parameter to carry, and inventing one that
    is handed the same value at every site proves nothing."""
    repo = param_repo(tmp_path,
                      sites=(("switch", "DemoSwitch"),
                             ("climate", "DemoSwitch")))
    _refuses(pz.plan_parameterized_merge(param_cluster(), repo),
             "no substitution points", "literal")


def test_refuses_when_a_binding_is_not_statically_resolvable_at_a_site(
        tmp_path):
    """"The tool will not guess what a site would pass." A table cell
    the tool had to invent is a behavior the tool invented."""
    repo = param_repo(tmp_path, entity_imports=False)
    reason = _refuses(pz.plan_parameterized_merge(param_cluster(), repo),
                      "democlimate", "pkg/climate.py")
    assert "resolv" in reason.lower() or "binding" in reason.lower()


def test_refuses_when_the_portability_gate_refuses_the_shared_form(tmp_path):
    """Portability in parameterized form: the substitution table
    describes the differences the tool FOUND; the portability gate is what
    establishes there are no others."""
    repo = param_repo(tmp_path)
    for stem, value in (("switch", '("a", "b")'), ("climate", '("a",)')):
        p = repo / "pkg" / f"{stem}.py"
        p.write_text(p.read_text(encoding="utf-8")
                     .replace("from .const import DOMAIN\n",
                              f"OPTIONS = {value}\n")
                     .replace("core.data[DOMAIN]", "core.data[OPTIONS]"),
                     encoding="utf-8", newline="\n")
    _refuses(pz.plan_parameterized_merge(param_cluster(), repo), "options")


def test_refuses_more_substitution_points_than_the_bound(tmp_path):
    repo = param_repo(tmp_path)
    pkg = repo / "pkg"
    (pkg / "entity.py").write_text(
        "".join(f"class E{i}{s}:\n    pass\n\n\n"
                for s in ("A", "B") for i in range(4)),
        encoding="utf-8", newline="\n")
    body = ('from .entity import E0{s}\nfrom .entity import E1{s}\n'
            'from .entity import E2{s}\nfrom .entity import E3{s}\n\n\n'
            'async def async_start_platform(core, entry, add) -> None:\n'
            '    """Set up."""\n'
            '    add([E0{s}(entry), E1{s}(entry), E2{s}(entry), '
            'E3{s}(entry)])\n')
    (pkg / "switch.py").write_text(body.format(s="A"), encoding="utf-8",
                                   newline="\n")
    (pkg / "climate.py").write_text(body.format(s="B"), encoding="utf-8",
                                    newline="\n")
    reason = _refuses(pz.plan_parameterized_merge(param_cluster(), repo),
                      "substitution point")
    assert str(pz.MAX_SUBSTITUTION_POINTS) in reason


def test_refuses_a_whole_class_cluster(tmp_path):
    """Class-shaped divergence is never a substitution point, and the
    subclass-hook arm can therefore never fire. Named and eliminated by
    construction rather than left as an ambiguous "future work"."""
    repo = param_repo(tmp_path)
    for stem, cls in (("switch", "DemoSwitch"), ("climate", "DemoClimate")):
        (repo / "pkg" / f"{stem}.py").write_text(
            f"from .entity import {cls}\n\n\n"
            f"class Platform:\n"
            f"    \"\"\"A platform.\"\"\"\n\n"
            f"    entity = {cls}\n",
            encoding="utf-8", newline="\n")
    cluster = param_cluster()
    for m in cluster["members"]:
        m["anchor"] = m["file"] + "::Platform"
    cluster["medoid"] = cluster["members"][0]["anchor"]
    _refuses(pz.plan_parameterized_merge(cluster, repo), "class")


def test_refuses_a_substitution_point_inside_the_signature(tmp_path):
    """A NARROWING, stated rather than hidden: a point could sit in
    a signature default, but the shared unit's own default would then have to
    reference the parameter it is a default FOR. That cannot be expressed, so
    it refuses instead of emitting a shared unit that NameErrors at def
    time."""
    repo = param_repo(tmp_path)
    for stem, cls in (("switch", "DemoSwitch"), ("climate", "DemoClimate")):
        p = repo / "pkg" / f"{stem}.py"
        p.write_text(p.read_text(encoding="utf-8")
                     .replace("    async_register_items,\n",
                              f"    async_register_items,\n    factory={cls},\n")
                     .replace(f"    entity = {cls}(coordinator, entry)",
                              "    entity = factory(coordinator, entry)"),
                     encoding="utf-8", newline="\n")
    _refuses(pz.plan_parameterized_merge(param_cluster(), repo), "signature")


def test_an_attr_point_carries_the_whole_expression(tmp_path):
    """`Platform.MEDIA_PLAYER` vs `Platform.BUTTON`: the base name is
    identical at every site and only the attribute differs. The binding is
    the WHOLE expression; nothing needs to resolve the attribute, because it
    is never hoisted — it is evaluated at the site that already evaluates
    it. Only the BASE has to be portable, which the gate already checks."""
    repo = param_repo(tmp_path)
    for stem, cls, attr in (("switch", "DemoSwitch", "SWITCH"),
                            ("climate", "DemoClimate", "CLIMATE")):
        p = repo / "pkg" / f"{stem}.py"
        p.write_text(p.read_text(encoding="utf-8")
                     .replace(f"from .entity import {cls}\n",
                              "from .entity import Platform\n")
                     .replace("core.data[DOMAIN]", f"core.data[Platform.{attr}]")
                     .replace(f"    entity = {cls}(coordinator, entry)",
                              "    entity = coordinator.build(entry)"),
                     encoding="utf-8", newline="\n")
    (repo / "pkg" / "entity.py").write_text(
        "class Platform:\n    SWITCH = 'switch'\n    CLIMATE = 'climate'\n",
        encoding="utf-8", newline="\n")
    out = pz.plan_parameterized_merge(param_cluster(), repo)
    assert out["ok"], out.get("reason")
    p = out["parameters"][0]
    assert p["kind"] == "attr"
    assert p["point"] == "Platform.SWITCH"
    assert p["parameter"] == "platform_switch"
    cells = {b["file"]: b["binding"] for b in p["bindings"]}
    assert cells == {MEDOID: "Platform.SWITCH", OTHER: "Platform.CLIMATE"}
    # the evidence points at the BASE's import — the only thing that has to
    # be portable for this shape
    ev = {b["file"]: b["evidence"] for b in p["bindings"]}
    assert ev[OTHER].endswith("from .entity import Platform")
    assert "core.data[platform_switch]" in out["shared_code"]
    shim = {e["file"]: e["replacement"] for e in out["edits"]}[OTHER]
    assert "platform_switch=Platform.CLIMATE" in shim

    # and the whole sequence still proves it per site — rec["pins"][key] is
    # {n: pin_at_n, ...}, one pin per _DUAL_ITER_N value, not a single flat pin
    rec = pz.record_parameterized_outputs(out, repo)
    assert rec["ok"], rec.get("reason")
    pin_by_n = rec["pins"][OTHER + "::async_start_platform"]
    assert set(pin_by_n) == set(pz._DUAL_ITER_N)
    for n in pz._DUAL_ITER_N:
        assert any("Platform.CLIMATE" in s
                   for s in pz._pin_strings(pin_by_n[n])), n


def test_refuses_a_point_whose_spelling_is_also_bound_in_the_body(tmp_path):
    """The same spelling meaning two things in one unit. The free reference
    at the outer scope is a real substitution point; the comprehension
    variable of the same name is not, and a rewrite would touch both. It
    might come out equivalent — "might" is not the standard."""
    repo = param_repo(tmp_path)
    for stem, cls in (("switch", "DemoSwitch"), ("climate", "DemoClimate")):
        p = repo / "pkg" / f"{stem}.py"
        p.write_text(p.read_text(encoding="utf-8").replace(
            f"    entity = {cls}(coordinator, entry)",
            f"    seen = [{cls} for {cls} in coordinator.known]\n"
            f"    entity = {cls}(coordinator, entry, seen)"),
            encoding="utf-8", newline="\n")
    reason = _refuses(pz.plan_parameterized_merge(param_cluster(), repo),
                      "demoswitch", "bound")
    assert "two things" in reason


def test_bound_names_are_collected_at_every_scope_depth():
    """The guard above is only as good as this walk. A binding inside a
    comprehension, a nested def, an `except as`, or a `global` must all
    register; a narrower per-frame analysis misses every one of them."""
    fdef = ast.parse(
        "async def f(core, add):\n"
        '    """d."""\n'
        "    items = [Comp for Comp in core.things]\n"
        "    def inner():\n"
        "        global Glob\n"
        "        Nested = 1\n"
        "        return Nested\n"
        "    try:\n"
        "        add(items)\n"
        "    except ValueError as Err:\n"
        "        raise Err\n").body[0]
    got = pz._all_bound_names(fdef)
    for name in ("f", "core", "add", "items", "Comp", "inner", "Nested",
                 "Err", "Glob"):
        assert name in got, name


def test_refuses_a_member_file_that_is_missing(tmp_path):
    repo = param_repo(tmp_path)
    (repo / "pkg" / "climate.py").unlink()
    _refuses(pz.plan_parameterized_merge(param_cluster(), repo), "missing")


def test_refuses_a_same_site_cluster(tmp_path):
    repo = param_repo(tmp_path)
    cluster = param_cluster()
    cluster["members"][1] = dict(cluster["members"][0])
    _refuses(pz.plan_parameterized_merge(cluster, repo), "same")


def test_every_refusal_reads_as_plain_words_not_an_error_code(tmp_path):
    """Refuse-by-default in plain words, never a traceback and never
    'error'."""
    repo = param_repo(tmp_path, entity_imports=False)
    out = pz.plan_parameterized_merge(param_cluster(), repo)
    assert not out["ok"]
    assert not out["reason"].lower().startswith("error")
    assert len(out["reason"].split()) > 8      # a sentence, not a code
