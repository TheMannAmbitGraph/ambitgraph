"""The map page's dim ink -- the colour of its small secondary text: column
heads, file paths under a name, line numbers, notes, a chart's legend -- reads
at the WCAG 2 text floor of 4.5:1 against every ground it is drawn on, in the
dark theme and the light theme, and stays quieter than the page's main ink.

The pins read the stylesheet the page SHIPS: the <style> text of the
standalone map page itself, with the embed's token blocks and the page's root
blocks resolved per theme from that text, never a copy of the values. The
contrast arithmetic is this file's own, written out step by step so a reader
can check it against the WCAG 2 definitions of relative luminance and
contrast ratio.

The pins:
  * the dim ink against each ground it sits on, per theme, reaches 4.5:1;
  * against each of those grounds it stays below the main ink and the muted
    ink, so the floor is never met by turning secondary text into primary;
  * the constant-dark chip band under the whole map carries the dim ink as
    a literal (the band never follows the theme, so neither does its ink):
    that literal is the dark theme's dim ink and reaches 4.5:1 on the band;
  * no module paints the dim ink, or any other SVG text or line, with a
    literal colour in place of the token, since a literal never follows the
    theme.
"""
import re
from pathlib import Path

from ambitgraph import omniscient_next
from ambitgraph.omniscient_next import standalone

# the WCAG 2 contrast floor for text under 18pt (24px) regular or 14pt bold
TEXT_FLOOR = 4.5

# the grounds the dim ink's text is drawn on, by the embed's token names:
# --void is the embed's own ground (the panes, the Graph's canvas), --panel
# the rail, the tables, the cards and the search list, --panel2 the drawing
# canvases, a chart's cards and a hovered or chosen row, --inset the search
# field whose placeholder is written in the dim ink
EMBED_GROUNDS = ("void", "panel", "panel2", "inset")

# each theme's two token blocks as the page writes them: the embed's scoped
# block, then the page's own root block, whose --bg is the standalone page's
# body ground around the embed
THEME_BLOCKS = {
    "dark": (".cp-next-shell", ":root"),
    "light": ('html[data-theme="light"] .cp-next-shell', 'html[data-theme="light"]'),
}

# the values the dim ink held while it read under the floor: a copy of either
# left in a module would draw a theme-blind ink under the floor
FORMER_DIM_VALUES = ("#6b788e", "#6d7683")


def _linear_channel(value):
    """One sRGB channel as linear light, per WCAG 2's relative luminance.

    The 0..255 value is scaled to c in 0..1; c at or below 0.04045 is c / 12.92,
    and above it is ((c + 0.055) / 1.055) raised to the power 2.4.

    @param value: the channel's 8-bit value (int)
    @return: the channel's linear light, 0..1 (float)
    """
    c = value / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _relative_luminance(colour):
    """A #rrggbb colour's relative luminance: L = 0.2126 R + 0.7152 G + 0.0722 B,
    over the three linear channels.

    @param colour: a six-digit hex colour (str)
    @return: the luminance, 0 for black to 1 for white (float)
    """
    assert re.fullmatch(r"#[0-9a-fA-F]{6}", colour), "not a #rrggbb colour: {!r}".format(colour)
    red, green, blue = (_linear_channel(int(colour[i:i + 2], 16)) for i in (1, 3, 5))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _contrast(first, second):
    """The WCAG 2 contrast ratio of two colours: (L1 + 0.05) / (L2 + 0.05), where
    L1 is the lighter colour's relative luminance and L2 the darker's. It runs
    from 1 (the same colour) to 21 (black on white), whichever order they come in.

    @param first: a six-digit hex colour (str)
    @param second: a six-digit hex colour (str)
    @return: the ratio (float)
    """
    lighter, darker = sorted((_relative_luminance(first), _relative_luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def _shipped_css(tmp_path):
    """Every <style> the standalone map page writes, joined, with comments dropped.

    A run folder with no scan in it still draws the whole page head: the
    stylesheet does not depend on the scan.

    @param tmp_path: an empty folder standing for the run (Path)
    @return: the stylesheet text (str)
    """
    page = standalone.standalone_page(str(tmp_path))
    styles = re.findall(r"<style>(.*?)</style>", page, flags=re.S)
    assert styles, "the standalone page writes no <style>"
    return re.sub(r"/\*.*?\*/", "", "\n".join(styles), flags=re.S)


def _tokens(css, selector):
    """The custom properties of the first rule whose selector is exactly
    `selector` and that declares a --dim, by name without the dashes.

    @param css: the stylesheet text (str)
    @param selector: the rule's selector as the stylesheet writes it (str)
    @return: name -> value (dict of str)
    """
    for rule in re.finditer(r"(?:^|\})\s*" + re.escape(selector) + r"\s*\{([^}]*)\}", css, flags=re.M):
        declared = {name: value.strip()
                    for name, value in re.findall(r"--([\w-]+)\s*:\s*([^;]+);", rule.group(1))}
        if "dim" in declared:
            return declared
    raise AssertionError("the page carries no {} rule declaring --dim".format(selector))


def _theme(css, theme):
    """One theme's dim, muted and main inks and its grounds, resolved from the
    page's own token blocks.

    @param css: the stylesheet text (str)
    @param theme: "dark" or "light" (str)
    @return: (inks, grounds), each a name -> #rrggbb mapping (tuple of dicts)
    """
    embed_selector, root_selector = THEME_BLOCKS[theme]
    embed, root = _tokens(css, embed_selector), _tokens(css, root_selector)
    inks = {name: embed[name] for name in ("dim", "muted", "ink")}
    grounds = {name: embed[name] for name in EMBED_GROUNDS}
    grounds["page (--bg)"] = root["bg"]
    return inks, grounds


def test_the_dim_ink_reaches_four_and_a_half_to_one_against_every_ground_in_both_themes(tmp_path):
    """Each ground the dim ink's text sits on, in each theme, against the dim
    ink of that theme: every ratio is printed, and each must reach 4.5:1."""
    css = _shipped_css(tmp_path)
    lines, failing = [], 0
    for theme in THEME_BLOCKS:
        inks, grounds = _theme(css, theme)
        for ground, value in grounds.items():
            ratio = _contrast(inks["dim"], value)
            under = ratio < TEXT_FLOOR
            failing += under
            lines.append("{:5} --dim {} on {:<12} {}: {:.2f}:1{}".format(
                theme, inks["dim"], ground, value, ratio, "  UNDER 4.5" if under else ""))
    assert not failing, "the dim ink against its grounds:\n" + "\n".join(lines)


def test_the_dim_ink_stays_quieter_than_the_main_ink_on_every_ground(tmp_path):
    """Against each ground, in each theme, the dim ink's ratio is lower than the
    main ink's and the muted ink's, so the floor is never met by making the
    secondary text read as primary."""
    css = _shipped_css(tmp_path)
    lines, louder = [], 0
    for theme in THEME_BLOCKS:
        inks, grounds = _theme(css, theme)
        for ground, value in grounds.items():
            dim, muted, ink = (_contrast(inks[name], value) for name in ("dim", "muted", "ink"))
            wrong = not dim < muted < ink
            louder += wrong
            lines.append("{:5} on {:<12}: dim {:.2f}  muted {:.2f}  ink {:.2f}{}".format(
                theme, ground, dim, muted, ink, "  NOT QUIETER" if wrong else ""))
    assert not louder, "the inks against each ground:\n" + "\n".join(lines)


def test_the_chip_bands_dim_labels_are_the_dark_dim_ink_and_reach_the_floor_on_the_band(tmp_path):
    """The chip band under the whole map is constant dark in both themes, so its
    labels carry the dark theme's dim ink as a literal: each label the band
    writes in a literal colour is that ink, and reaches 4.5:1 on the band."""
    css = _shipped_css(tmp_path)
    dark_dim = _theme(css, "dark")[0]["dim"]
    band = re.search(r"(?:^|\})\s*\.wm-chips\s*\{[^}]*background:(#[0-9a-fA-F]{6})", css, flags=re.M)
    assert band, "the page carries no .wm-chips band with a literal ground"
    labels = re.findall(r"(?:^|\})\s*(\.wm-chips \.[\w-]+)\s*\{[^}]*?(?:^|;|\{)\s*color:(#[0-9a-fA-F]{6})",
                        css, flags=re.M)
    assert labels, "the band writes no label in a literal colour"
    lines, wrong = [], 0
    for selector, colour in labels:
        ratio = _contrast(colour, band.group(1))
        bad = colour.lower() != dark_dim.lower() or ratio < TEXT_FLOOR
        wrong += bad
        lines.append("{} {} on the band {}: {:.2f}:1 (dark --dim is {}){}".format(
            selector, colour, band.group(1), ratio, dark_dim, "  WRONG" if bad else ""))
    assert not wrong, "the band's labels:\n" + "\n".join(lines)


def test_no_module_paints_the_dim_ink_or_an_svg_mark_in_a_literal_colour(tmp_path):
    """A literal colour never follows the theme. No module draws SVG text or a
    line with a literal fill or stroke, and no module writes the dim ink's value
    -- either theme's, or a value it held while it read under the floor -- as a
    literal in place of the token."""
    css = _shipped_css(tmp_path)
    dims = {_theme(css, theme)[0]["dim"].lower() for theme in THEME_BLOCKS}
    dims.update(FORMER_DIM_VALUES)
    found = []
    for module in omniscient_next._MODULES:
        source = (Path(omniscient_next._DIR) / module).read_text(encoding="utf-8")
        for number, line in enumerate(source.splitlines(), 1):
            literal_mark = re.search(r'<text[^>]*\bfill="#[0-9a-fA-F]{3,6}"|\bstroke="#[0-9a-fA-F]{3,6}"', line)
            literal_dim = [value for value in dims if value in line.lower()]
            if literal_mark or literal_dim:
                found.append("{}:{}: {}".format(module, number, line.strip()[:140]))
    assert not found, "a literal colour where the token belongs:\n" + "\n".join(found)
