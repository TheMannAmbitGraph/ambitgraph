"""Library "MDs" section — the taxonomy.

Two axes over the instruction assets:
  Axis A — WHO (binds): personal / team / organizational, PLUS the separate
  control edge (who may change it) — binding and control are different edges.
  Axis B — TYPE: practices canon / orientation / manual / scan vocabulary /
  policy / budget.
v0 is read-only over what the CLI already collects; budget.json is the
deliberately interesting row — binds a PERSON, controlled from ABOVE
(manager-set, immutable to the holder, lock glyph visible).
"""
import json

from test_shell import run_fixture, shell_html

from ambitgraph.cli import _library_assets
from ambitgraph.shell import build_shell


# --- fixtures ---------------------------------------------------------------

def mds_lib():
    """Assets already classified onto both axes (what _library_assets
    returns); an axis-less legacy dict rides along to prove it stays out."""
    return [
        {"name": "AGENTS.md", "kind": "practices canon",
         "owner": "the platform team", "may_edit": "owner + platform team",
         "detail": "the repo's own practices canon",
         "binds": "organizational", "control": "owner + platform team",
         "mtype": "practices canon", "locked": False,
         "path": "C:/repo/AGENTS.md",
         "text": "# canon\nrule one", "sha1": "a" * 40, "editable": True},
        {"name": "README.md", "kind": "orientation / manual",
         "owner": "the platform team", "may_edit": "owner + platform team",
         "detail": "operating manual",
         "binds": "organizational", "control": "owner + platform team",
         "mtype": "orientation / manual", "locked": False,
         "path": "C:/repo/README.md",
         "text": "# readme\nhello", "sha1": "b" * 40, "editable": True},
        {"name": "run-a vocabulary", "kind": "vocabulary config",
         "owner": "customer", "may_edit": "customer",
         "detail": "3 declared families",
         "binds": "team", "control": "customer",
         "mtype": "scan vocabulary", "locked": False,
         "path": "run-a/scan.json",
         "text": '{"tiles": "x"}', "sha1": "c" * 40, "editable": False},
        {"name": "budget.json", "kind": "budget config",
         "owner": "owner", "may_edit": "manager (operator-as-owner)",
         "detail": "the ASSUMED budget",
         "binds": "personal", "control": "manager (operator-as-owner)",
         "mtype": "policy / budget", "locked": True,
         "path": "C:/runs/budget.json",
         "text": '{"monthly_budget_usd": 500}', "sha1": "d" * 40,
         "editable": False},
        # legacy shape, no axes — must appear in lib.assets but never in MDs
        {"name": "stray.md", "kind": "unknown", "owner": "?", "may_edit": "?",
         "detail": "unclassified"},
    ]


def _mds_block(html: str) -> str:
    start = html.index('data-panel="lib.mds"')
    return html[start:html.index("</section>", start)]


def _view(html: str, axis: str) -> str:
    block = _mds_block(html)
    start = block.index(f'data-mds-view="{axis}"')
    other = "type" if axis == "person" else "person"
    try:
        end = block.index(f'data-mds-view="{other}"', start)
    except ValueError:
        end = len(block)
    return block[start:end]


# --- the data layer: _library_assets carries both axes ----------------------

def test_library_assets_carry_both_axes(tmp_path):
    # the two canon files come from a repo_root the test builds, never from
    # the checkout the suite happens to run in
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    (repo_root / "AGENTS.md").write_text("# canon\nrule one\n",
                                         encoding="utf-8")
    (repo_root / "README.md").write_text("# readme\nhello\n",
                                         encoding="utf-8")
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    (runs_dir / "budget.json").write_text(
        json.dumps({"developer": "Keeper", "monthly_budget_usd": 500}),
        encoding="utf-8")
    runs = [{"name": "run-a",
             "scan_meta": {"config": {"vocabulary": {"tiles": "x",
                                                     "crons": "y"}}}}]
    assets = {a["name"]: a
              for a in _library_assets(runs_dir, runs, repo_root=repo_root)}

    agents = assets["AGENTS.md"]
    assert agents["binds"] == "organizational"
    assert agents["mtype"] == "practices canon"
    assert agents["locked"] is False
    assert agents["path"] == str(repo_root / "AGENTS.md")

    readme = assets["README.md"]
    assert readme["path"] == str(repo_root / "README.md")
    assert readme["binds"] == "organizational"
    # README's TYPE: it is the operating manual
    assert readme["mtype"] == "orientation / manual"

    vocab = assets["run-a vocabulary"]
    assert vocab["binds"] == "team"
    assert vocab["control"] == "customer"
    assert vocab["mtype"] == "scan vocabulary"
    assert vocab["path"] == "run-a/scan.json"

    budget = assets["budget.json"]
    assert budget["binds"] == "personal"          # binds operator-as-developer
    assert "manager" in budget["control"]         # controlled from ABOVE
    assert budget["mtype"] == "policy / budget"
    assert budget["locked"] is True               # the first manager-set asset
    assert budget["path"].endswith("budget.json")

    for a in assets.values():
        for field in ("binds", "control", "mtype", "path"):
            assert a.get(field), (a["name"], field)


# --- the screen: one MDs block, two client-side pivots ----------------------

def test_mds_block_present_with_two_pivots():
    html = shell_html(library=mds_lib())
    block = _mds_block(html)
    assert "MDs — the instruction fabric" in block
    assert 'data-mds-pivot="person"' in block
    assert 'data-mds-pivot="type"' in block
    assert 'data-mds-view="person"' in block
    assert 'data-mds-view="type"' in block
    # server-rendered default: person view visible, type view hidden
    type_open = block.index('data-mds-view="type"')
    type_tag = block[block.rindex("<", 0, type_open):
                     block.index(">", type_open)]
    assert "hidden" in type_tag


def test_mds_groups_by_person_and_by_type():
    html = shell_html(library=mds_lib())
    person = _view(html, "person")
    for label in ("Personal", "Team", "Organizational"):
        assert label in person, label
    # budget.json sits in the Personal group of the person pivot
    assert person.index("Personal") < person.index("budget.json") \
        < person.index("Team")
    typev = _view(html, "type")
    for label in ("practices canon", "orientation / manual",
                  "scan vocabulary", "policy / budget"):
        assert label in typev, label


def _card_slice(view: str, name: str) -> str:
    # slice card-to-next-card — a "</div></div>" anchor stops at
    # the panel's nested divs, silently truncating what it checks.
    start = view.index(f'data-mds-card="{name}"')
    try:
        end = view.index("data-mds-card=", start + 1)
    except ValueError:
        end = len(view)
    return view[start:end]


def test_manager_set_lock_only_on_locked_asset():
    html = shell_html(library=mds_lib())
    person = _view(html, "person")
    budget_card = _card_slice(person, "budget.json")
    assert 'href="#ic-lock"' in budget_card
    assert "manager-set — immutable to the holder" in budget_card
    agents_card = _card_slice(person, "AGENTS.md")
    assert "ic-lock" not in agents_card
    assert "immutable" not in agents_card


def test_mds_cards_show_control_edge_and_source():
    html = shell_html(library=mds_lib())
    person = _view(html, "person")
    assert "controlled by" in person
    assert "run-a/scan.json" in person
    assert "manager (operator-as-owner)" in person


def test_mds_list_stays_form_free_outside_hidden_editor_shells():
    # MDs are EDITABLE, so the law is narrower than "no form elements
    # anywhere": the card LIST
    # renders read-only — every <textarea> lives inside a server-hidden
    # [data-mds-editor] shell, and nothing else form-shaped exists.
    block = _mds_block(shell_html(library=mds_lib()))
    for banned in ("<input", "<select", "<form"):
        assert banned not in block, banned
    n_ta = block.count("<textarea")
    assert n_ta > 0                      # the editor exists
    assert n_ta == block.count("data-mds-editor")
    idx = 0
    for _ in range(n_ta):
        idx = block.index("data-mds-editor", idx)
        shell_tag = block[block.rindex("<", 0, idx):block.index(">", idx)]
        assert "hidden" in shell_tag     # never live in the list view
        idx += 1


def test_mds_axisless_assets_stay_out_and_empty_state_is_honest():
    html = shell_html(library=mds_lib())
    block = _mds_block(html)
    assert "stray.md" not in block                # unclassified: assets only
    assert "stray.md" in html                     # ...but still in lib.assets
    empty = _mds_block(shell_html(library=[]))
    assert "no md instruction files" in empty.lower()


def test_mds_pivot_persists_via_cpstore():
    html = shell_html(library=mds_lib())
    assert "cpStore('mds-pivot'" in html or 'cpStore("mds-pivot"' in html


def test_mds_pivot_allowlists_the_stored_value():
    # a stale/corrupted persisted value (e.g.
    # 'organizational' — a live value from the OTHER axis) must fall back to
    # 'person', never hide BOTH views with no recovery cue. The guard is the
    # mdsAxis() allowlist; every mdsApply call must route through it.
    html = shell_html(library=mds_lib())
    assert "function mdsAxis(" in html
    assert "raw === 'type' ? 'type' : 'person'" in html
    js = html[html.index("function mdsAxis("):]
    assert "mdsApply(mdsAxis(" in js
    # no unguarded mdsApply(cpStore(...)) call path remains
    assert "mdsApply(cpStore(" not in html


def test_mds_card_names_are_escaped():
    lib = mds_lib()
    lib[0]["name"] = "<script>alert(1)</script>"
    html = shell_html(library=lib)
    assert "<script>alert" not in html
    assert "&lt;script&gt;alert" in html
