"""The Ratify screen's stylesheet: the behaviours the screen relies on, read from the sheet's own text.

The sheet is a block of rules inserted into the shell's stylesheet. These tests pin what a person sees it do: the
progress bar stays in view while the queue scrolls and stands lifted above the cards it passes over, a ruled card
drops its advice and its safety steps, keeps its controls and reads as done, the controls answer the pointer, the
chosen sort and an activated definition are marked, the sort pills wrap when the bar is narrow, the small shared
pieces other screens reuse are styled outside the Ratify-only parents, and every colour comes from the theme
variables so one rule serves both themes.
"""
import re

from ambitgraph.report import RATIFY_CSS

# a colour written as a literal instead of a theme variable: a hex value, an rgb()/rgba()/hsl() call
_LITERAL_COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\(")

# the shared pieces other screens draw with the same class names, each named by its own class
_SHARED_PIECES = ("chips", "chip", "count", "term")

# parents that exist only on the Ratify screen; a selector under one of them cannot reach another screen
_RATIFY_ONLY_PARENTS = ("[data-ratify", ".qcard", ".card", ".queue", ".progressbar", ".explainer", ".queuebar")


def _rules(css):
    """Split a stylesheet into its rules, keeping the innermost rule of any grouped block.

    @param css: stylesheet text (str)
    @return: one (selectors, declarations) pair per rule; selectors split on commas and stripped, declarations with
             all white space removed (list[tuple[list[str], str]])
    """
    without_comments = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    # each match is "selector list { declarations }" with no brace inside either part
    return [([selector.strip() for selector in head.split(",")], re.sub(r"\s+", "", body))
            for head, body in re.findall(r"([^{}]+)\{([^{}]*)\}", without_comments)]


def test_the_progress_bar_stays_in_view_while_the_queue_scrolls():
    sticky = [selectors for selectors, body in _rules(RATIFY_CSS)
              if "position:sticky" in body and any(".progressbar" in selector for selector in selectors)]
    assert sticky


def test_a_ruled_card_hides_its_advice_and_its_discuss_button():
    hidden = [selector for selectors, body in _rules(RATIFY_CSS) if "display:none" in body
              for selector in selectors if ".done" in selector]
    for piece in (".suggest", ".evid", ".discuss"):
        assert any(piece in selector for selector in hidden), piece


def _declared(selector_pattern, css=RATIFY_CSS):
    """Collect the declarations of every rule with a selector that matches a pattern.

    @param selector_pattern: a regular expression searched in each selector (str)
    @param css: stylesheet text (str)
    @return: the declaration blocks of the matching rules, white space removed (list[str])
    """
    pattern = re.compile(selector_pattern)
    return [body for selectors, body in _rules(css) if any(pattern.search(selector) for selector in selectors)]


def _value(body, prop):
    """Read one property's value from a declaration block written without white space.

    @param body: declarations with all white space removed (str)
    @param prop: the property name, e.g. "box-shadow" (str)
    @return: the value, or None when the block does not set the property (str | None)
    """
    # the property must start the block or follow a semicolon, so "box-shadow" never matches inside another name
    found = re.search(r"(?:^|;)%s:([^;]+)" % re.escape(prop), body)
    return found.group(1) if found else None


def test_the_progress_bar_is_lifted_above_the_cards_it_passes_over():
    # the bar itself: a selector ending in the class, not a piece inside the bar or its hidden state
    bodies = _declared(r"\.progressbar$")
    shadows = [_value(body, "box-shadow") for body in bodies]
    assert any(shadow and shadow != "none" for shadow in shadows)
    layers = [_value(body, "z-index") for body in bodies]
    assert any(layer and layer.isdigit() and int(layer) > 0 for layer in layers)


def test_a_ruled_card_hides_its_numbered_safety_steps():
    hidden = [selector for selectors, body in _rules(RATIFY_CSS) if "display:none" in body
              for selector in selectors if ".done" in selector]
    assert any(re.search(r"\.safety(?![\w-])", selector) for selector in hidden)


def test_a_ruled_card_keeps_its_header_its_ruling_choices_and_its_fold():
    hidden = [selector for selectors, body in _rules(RATIFY_CSS) if "display:none" in body
              for selector in selectors if ".done" in selector]
    for piece in (r"\.hd", r"\.rule", r"label\.r", r"\.safety-fold", r"\.safety-lead"):
        kept = re.compile(piece + r"(?![\w-])")
        assert not any(kept.search(selector) for selector in hidden), piece


def test_a_ruled_card_reads_as_done_faded_and_flat():
    bodies = _declared(r"^\.qcard\.done$")
    opacities = [_value(body, "opacity") for body in bodies]
    assert any(opacity and float(opacity) < 1 for opacity in opacities)
    assert "none" in [_value(body, "box-shadow") for body in bodies]


def test_a_queue_card_lifts_under_the_pointer():
    shadows = [_value(body, "box-shadow") for body in _declared(r"\.qcard:hover$")]
    assert any(shadow and shadow != "none" for shadow in shadows)


def test_the_discuss_and_download_buttons_answer_the_pointer():
    assert any(_value(body, "color") or _value(body, "border-color") for body in _declared(r"\.discuss:hover$"))
    assert any(_value(body, "background") for body in _declared(r"button\.dl:hover$"))


def test_the_chosen_sort_is_filled_with_the_accent():
    bodies = _declared(r"\.sortctl.*button\.on$")
    assert any(_value(body, "background") == "var(--accent)" for body in bodies)


def test_the_sort_control_lets_its_pills_wrap_in_a_narrow_bar():
    # the control itself, not a pill inside it or its hidden state
    bodies = _declared(r"\.sortctl$")
    wrapping = [value for body in bodies for value in (_value(body, "flex-wrap"), _value(body, "flex-flow")) if value]
    # "wrap" or "wrap-reverse" as a whole word, so "nowrap" does not count
    assert any(re.search(r"(?<![\w-])wrap(?:-reverse)?(?![\w-])", value) for value in wrapping)


def test_an_activated_definition_is_highlighted():
    bodies = _declared(r"\.hl(?![\w-])")
    assert any(_value(body, "background") == "var(--hl)" for body in bodies)


def test_a_term_word_shows_the_help_pointer():
    assert any(_value(body, "cursor") == "help" for body in _declared(r"^\.term$"))


def test_the_suggestion_strip_is_a_gradient_of_the_warning_tints():
    grounds = [_value(body, "background") or "" for body in _declared(r"\.suggest$")]
    assert any(ground.startswith("linear-gradient(") and "var(--warn-grad-a)" in ground
               and "var(--tint-warn)" in ground for ground in grounds)


def test_the_shared_pieces_are_styled_wherever_they_appear():
    selectors = [selector for rule_selectors, _ in _rules(RATIFY_CSS) for selector in rule_selectors]
    for piece in _SHARED_PIECES:
        # the class itself, not a longer class name that starts with it
        names_piece = re.compile(r"\.%s(?![\w-])" % piece)
        reaching = [selector for selector in selectors if names_piece.search(selector)
                    and not any(parent in selector for parent in _RATIFY_ONLY_PARENTS)]
        assert reaching, piece


def test_every_colour_comes_from_the_theme_variables():
    without_comments = re.sub(r"/\*.*?\*/", "", RATIFY_CSS, flags=re.S)
    assert _LITERAL_COLOUR.findall(without_comments) == []
