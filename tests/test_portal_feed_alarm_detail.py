"""Feed-block alarm, two additions (RED-first):

`alarm.detail` — the name of a feed field whose value renders in the
alarm's own "what" line when the alarm fires. For example:
the CI block said "result is unknown" and nothing else, while the feed's
`cause` said plainly "jobs never started — spending-limit block". A stat
chip was tried for the cause and CLIPPED (a sentence is not a stat); the
alarm's what-line is where a sentence lives.

`alarm.unmeasured` — a list of values of the alarm field that mean "no
measurement happened" (unknown, stale). They still ALARM (the condition
is unchanged, the block stays unhideable), but they render amber, not
red, and the head says "not measured" — because "jobs never started" is
not "the build failed", and a page that paints both the same colour is
claiming a failure nobody measured. Both keys are config-declared: the
engine reserves no vocabulary.
"""
import pytest

from ambitgraph.portal import PortalError

from test_portal_feed import _built, _feed_cfg, _load, _seg, _stamp

CAUSE = "jobs never started (no runner assigned) - spending-limit block"


def _alarm_cfg(**extra):
    a = {"field": "result", "not_equals": "success"}
    a.update(extra)
    return _feed_cfg(alarm=a)


def _feed(result="unknown", **extra):
    d = {"generated_at": _stamp(), "result": result}
    d.update(extra)
    return d


# --- the loader --------------------------------------------------------------

def test_alarm_detail_and_unmeasured_load(tmp_path):
    cfg = _load(tmp_path, {"v": 1, "blocks": [_alarm_cfg(
        detail="cause", unmeasured=["unknown", "stale"])]})
    alarm = cfg.panels[0]["alarm"]
    assert alarm["detail"] == "cause"
    assert alarm["unmeasured"] == ["unknown", "stale"]


@pytest.mark.parametrize("bad", [5, "", None, ["cause"]])
def test_alarm_detail_must_be_a_non_empty_string(tmp_path, bad):
    with pytest.raises(PortalError, match="detail must be"):
        _load(tmp_path, {"v": 1, "blocks": [_alarm_cfg(detail=bad)]})


@pytest.mark.parametrize("bad", ["unknown", [5], [""], [], None])
def test_alarm_unmeasured_must_be_a_non_empty_list_of_non_empty_strings(
        tmp_path, bad):
    with pytest.raises(PortalError, match="unmeasured must be"):
        _load(tmp_path, {"v": 1, "blocks": [_alarm_cfg(unmeasured=bad)]})


def test_an_unknown_alarm_key_still_refuses(tmp_path):
    # a pin, not a RED: the key set stays closed — a typo'd `details` is
    # an alarm line the author believes armed that silently is not
    with pytest.raises(PortalError):
        _load(tmp_path, {"v": 1, "blocks": [_alarm_cfg(details="cause")]})


# --- the what-line carries the detail --------------------------------------

def test_fired_alarm_what_line_carries_the_detail_field(tmp_path):
    html = _built(tmp_path, _alarm_cfg(detail="cause"),
                  feed_data=_feed(cause=CAUSE))
    seg = _seg(html, "portal.ci")
    assert f'<span class="cp-alarm__what">{CAUSE}' in seg
    assert "the declared condition (result is not success) holds" in seg


def test_detail_absent_from_the_feed_says_so_never_silent(tmp_path):
    html = _built(tmp_path, _alarm_cfg(detail="cause"), feed_data=_feed())
    seg = _seg(html, "portal.ci")
    assert "the feed carries no cause" in seg
    assert "the declared condition (result is not success) holds" in seg


@pytest.mark.parametrize("val", [0, False, 0.0])
def test_a_present_but_falsy_detail_value_is_drawn_never_read_as_absent(
        tmp_path, val):
    # a truthiness
    # check (`if dv:`) would tell the reader "the
    # feed carries no cause" about a feed that carries cause=0 — the
    # absent-is-not-false class, so it gets its own pin
    html = _built(tmp_path, _alarm_cfg(detail="cause"),
                  feed_data=_feed(cause=val))
    seg = _seg(html, "portal.ci")
    assert f'<span class="cp-alarm__what">{val} — the declared' in seg
    assert "the feed carries no cause" not in seg


def test_detail_value_is_escaped(tmp_path):
    html = _built(tmp_path, _alarm_cfg(detail="cause"),
                  feed_data=_feed(cause="<script>alert(1)</script> & co"))
    seg = _seg(html, "portal.ci")
    assert "<script>alert(1)" not in seg
    assert "&lt;script&gt;alert(1)&lt;/script&gt; &amp; co" in seg


def test_detail_is_not_drawn_when_the_alarm_does_not_fire(tmp_path):
    html = _built(tmp_path, _alarm_cfg(detail="cause"),
                  feed_data=_feed(result="success", cause=CAUSE))
    seg = _seg(html, "portal.ci")
    assert "cp-alarm" not in seg
    assert CAUSE not in seg


# --- unmeasured: amber, "not measured", still an alarm ----------------------

def test_unmeasured_value_renders_amber_and_says_not_measured(tmp_path):
    html = _built(tmp_path, _alarm_cfg(unmeasured=["unknown", "stale"]),
                  feed_data=_feed(result="unknown"))
    seg = _seg(html, "portal.ci")
    assert '<div class="cp-alarm cp-alarm--unmeasured">' in seg
    assert "CI: not measured — result is unknown" in seg
    # still an alarm: unhideable, and the condition line is unchanged
    head = html.split('data-panel="portal.ci"')[1].split(">")[0]
    assert "data-nohide" in head
    assert "the declared condition (result is not success) holds" in seg


def test_a_value_not_listed_as_unmeasured_stays_red(tmp_path):
    html = _built(tmp_path, _alarm_cfg(unmeasured=["unknown", "stale"]),
                  feed_data=_feed(result="failure"))
    seg = _seg(html, "portal.ci")
    assert '<div class="cp-alarm"><b>CI: alarm — result is failure' in seg
    assert "cp-alarm--unmeasured" not in seg


def test_unmeasured_and_detail_compose(tmp_path):
    html = _built(tmp_path, _alarm_cfg(detail="cause",
                                       unmeasured=["unknown"]),
                  feed_data=_feed(result="unknown", cause=CAUSE))
    seg = _seg(html, "portal.ci")
    # the WHOLE what-line, through the condition sentence and the closing
    # tag: a prefix match must never let the soft+detail branch drop the
    # condition sentence unnoticed
    assert ('<div class="cp-alarm cp-alarm--unmeasured"><b>CI: not measured '
            '— result is unknown</b><span class="cp-alarm__what">'
            + CAUSE + ' — the declared condition (result is not success) '
            'holds.</span></div>') in seg


def test_the_stale_escalation_stays_red_whatever_unmeasured_says(tmp_path):
    block = _alarm_cfg(unmeasured=["unknown", "stale"])
    block["stale_after_minutes"] = 10  # a BLOCK key, not an alarm key
    html = _built(tmp_path, block,
                  feed_data={"generated_at": _stamp(minutes_ago=60),
                             "result": "unknown"})
    seg = _seg(html, "portal.ci")
    stale = seg.split("CI: the feed is stale")[0].rsplit("<div", 1)[1]
    assert 'class="cp-alarm"' in stale and "unmeasured" not in stale


def test_the_page_carries_the_unmeasured_style(tmp_path):
    html = _built(tmp_path, _alarm_cfg(unmeasured=["unknown"]),
                  feed_data=_feed(result="unknown"))
    assert ".cp-alarm--unmeasured {" in html
