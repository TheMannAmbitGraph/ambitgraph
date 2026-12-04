"""Safe-merge — JSP consolidation via the static include.

`<%@ include file= %>` is textual splicing at translation time, so JSP earns
a STRONGER proof than sampled behavior: after extraction, re-expanding the
include must reproduce every original file BYTE-FOR-BYTE — then the
translated servlet is unchanged by construction. Deterministic end to end;
no LLM stage.

Scope and honesty rules:
- Members must all be .jsp/.jspf and live under the declared --webroot
  (the include path is context-relative; without a webroot there is no
  valid path to write — refuse, never guess).
- The scan gives file + anchor line only, so the plan ESTABLISHES the span
  itself: grow a window around every member's anchor simultaneously while
  the lines stay byte-identical across ALL copies. No meaningful common
  block → refuse.
- The fragment lands under <webroot>/WEB-INF/includes/ — NEVER next to the
  page: a sibling .jspf in the webroot is served raw (source disclosure).
- All I/O is bytes; CRLF/LF and encodings pass through untouched.
"""
import difflib
import hashlib
import posixpath
import re
from pathlib import Path

from .explain import count_word     # ambitgraph/explain.py: the package's one word chooser
from .symbols import blank_comments, _norm_webroot

MIN_LINES = 3
_JSP_EXT = (".jsp", ".jspf")

# Anything except \n / \r\n: lone \r, VT, FF, FS, GS, RS, and the UTF-8
# encodings of U+0085/U+2028/U+2029. The SCANNER numbers lines
# Unicode-style (str.splitlines); this module numbers them \n-style — the
# two provably agree only when no exotic terminator exists, so files that
# carry one are refused rather than silently mis-anchored.
_EXOTIC_EOL = re.compile(
    rb"\r(?!\n)|[\x0b\x0c\x1c\x1d\x1e]|\xc2\x85|\xe2\x80[\xa8\xa9]")


def _lines(data: bytes) -> list:
    """Split the raw bytes into lines on "\\n" only, each line keeping its own terminator.

    Logic: keeps line endings attached, so "\\r\\n" rides along as line content;
    never uses bytes.splitlines, which splits on extra terminators and would
    desync from the scan's "\\n"-based line numbers.

    @param data: the file's raw bytes (bytes)
    @return: the lines, each ending in its own terminator except possibly the
        last fragment (list[bytes])
    """
    parts = data.split(b"\n")
    # restore the "\n" split() consumed, on every fragment but the last
    out = [p + b"\n" for p in parts[:-1]]
    # the trailing fragment (after the final "\n") carries no terminator; skip it if split() left it
    # empty
    if parts[-1]:
        out.append(parts[-1])
    return out


def _eol_of(line: bytes) -> bytes:
    """Return this line's end-of-line terminator, or empty when it has none.

    @param line: one line of raw bytes, terminator included if present (bytes)
    @return: b"\\r\\n", b"\\n", or b"" when the line carries no terminator (bytes)
    """
    if line.endswith(b"\r\n"):
        return b"\r\n"
    if line.endswith(b"\n"):
        return b"\n"
    return b""


# ── the *.jspf encoding proof ───────────────────────────────────────────────

def _is_utf8_name(encoding_name) -> bool:
    """Return whether an encoding name denotes UTF-8, regardless of case or hyphen.

    @param encoding_name: an encoding name as found in a directive or declaration, or None (str | None)
    @return: True when it normalizes to "UTF8" (bool)
    """
    # normalize case and strip hyphens before comparing, so "utf-8", "UTF8", "Utf-8" all match
    return bool(encoding_name) and encoding_name.upper().replace("-", "") == "UTF8"


def _web_xml_groups(raw: bytes) -> list:
    """Return each jsp-property-group's url-patterns and page-encoding, from web.xml.

    Logic: blanks XML comments first so a commented-out group is never read as
    a live declaration, then regex-extracts each group's url-pattern list and
    page-encoding.

    @param raw: the raw bytes of web.xml (bytes)
    @return: one (url_patterns, page_encoding) pair per jsp-property-group;
        page_encoding is None when the group declares none (list[tuple[list[str], str | None]])
    """
    # uses the shared blank_comments() helper, not an ad hoc re.sub, so an unterminated "<!--"
    # blanks straight to EOF the way a real XML container treats it, rather than leaving the
    # remainder live and visible to the group parser below
    text = blank_comments(raw.decode("utf-8", "replace"), "xml")
    out = []
    # regex-extract each <jsp-property-group> body; re.S lets "." cross newlines
    for body in re.findall(r"<jsp-property-group>(.*?)</jsp-property-group>",
                           text, re.S):
        # every url-pattern this group declares, trimmed of surrounding whitespace
        patterns = [p.strip() for p in
                re.findall(r"<url-pattern>([^<]*)</url-pattern>", body)]
        # a group may declare no page-encoding at all
        encoding = re.search(r"<page-encoding>([^<]*)</page-encoding>", body)
        # pair this group's patterns with its encoding, or None when it declared none
        out.append((patterns, encoding.group(1).strip() if encoding else None))
    return out


def _pattern_covers(pattern: str, url: str) -> bool:
    """Return whether a url-pattern (plain or "*.ext" wildcard) matches a URL.

    @param pattern: a jsp-property-group url-pattern, either exact or "*.ext" (str)
    @param url: the context-relative URL to test, leading "/" (str)
    @return: True when `pattern` matches `url` (bool)
    """
    if pattern.startswith("*."):
        # "*.ext" wildcard: match by suffix only, dropping the pattern's leading "*"
        return url.endswith(pattern[1:])
    return pattern == url


def _page_encoding_of(raw: bytes, url: str, groups: list):
    """Return the encoding the container reads this page's bytes with.

    Logic: checks the BOM, then the page directive (pageEncoding, else the
    contentType charset), then a matching jsp-property-group's page-encoding,
    in that precedence order.

    @param raw: the page's raw bytes (bytes)
    @param url: the page's context-relative URL, used to match a jsp-property-group (str)
    @param groups: (url_patterns, page_encoding) pairs from web.xml, as returned
        by _web_xml_groups (list[tuple[list[str], str | None]])
    @return: the encoding name, or None when nothing declares one — the
        container then defaults to ISO-8859-1, i.e. the page is NOT provably
        UTF-8 (str | None)
    """
    if raw.startswith(b"\xef\xbb\xbf"):
        return "UTF-8"
    # a directive inside a <%-- --%> comment is never processed by the
    # container — strip comments BEFORE searching, or a commented-out
    # pageEncoding spoofs the proof
    code = re.sub(rb"<%--.*?--%>", b"", raw, flags=re.S)
    # <%@ page pageEncoding="..."> directive, if the page declares one
    match = re.search(rb"""<%@\s*page\b[^%]*?pageEncoding\s*=\s*["']([^"']+)["']""",
                  code)
    if match:
        # the captured directive value, decoded as ASCII — an XML/JSP attribute value is never
        # binary
        return match.group(1).decode("ascii", "replace")
    # fallback: <%@ page contentType="...;charset=...">
    match = re.search(rb"""<%@\s*page\b[^%]*?contentType\s*=\s*["'][^"']*?"""
                  rb"""charset=([^"';\s]+)""", code)
    if match:
        # same decode as the pageEncoding branch above, for the contentType charset= capture
        return match.group(1).decode("ascii", "replace")
    # every covering jsp-property-group's declared encoding
    encodings = [encoding for patterns, encoding in groups
            if encoding and any(_pattern_covers(p, url) for p in patterns)]
    # first matching group wins; none covering this URL -> no declared encoding
    return encodings[0] if encodings else None


_JSPF_GROUP_INNER = (b"        <jsp-property-group>\n"
                     b"            <url-pattern>*.jspf</url-pattern>\n"
                     b"            <page-encoding>UTF-8</page-encoding>\n"
                     b"        </jsp-property-group>\n")
# WRAPPED adds the <jsp-config> container INNER itself lacks, for a web.xml with no existing
# <jsp-config> block to drop the group into
_JSPF_GROUP_WRAPPED = (b"    <jsp-config>\n" + _JSPF_GROUP_INNER
                       + b"    </jsp-config>\n")


def _construct_spans(raw: bytes) -> list:
    """Return the byte span of every <% construct in a page, one pass over the file.

    Logic: scans for each "<%", classifies it as a comment (<%--), a
    declaration/scriptlet/expression (<%! / <% / <%=), or a directive (<%@),
    then finds that construct's own closing token; an unclosed construct runs
    to EOF. Mirrors Jasper's own lexing, so a <%@ include %> directive is only
    ever found at JSP top level — inside an open construct Jasper treats it as
    literal Java instead.

    @param raw: the page's raw bytes (bytes)
    @return: every construct's (start, end, tag) byte interval, end AFTER the
        closing token, in file order; callers bisect this list instead of
        re-lexing per candidate window (list[tuple[int, int, str]])
    """
    # spans collected so far, the scan cursor, and the file's byte length
    spans, i, length = [], 0, len(raw)
    while i < length:
        construct_start = raw.find(b"<%", i)
        if construct_start == -1:
            break
        if raw.startswith(b"<%--", construct_start):
            # a JSP comment's own tag and closing token are fixed; only the non-comment branch below
            # needs classifying
            tag, close = "<%--", b"--%>"
        else:
            # peek the single character right after "<%" to classify the construct
            next_char = raw[construct_start + 2:construct_start + 3]
            # "<%!"/"<%="/"<%@" for a typed construct, else bare "<%" for a scriptlet
            tag = "<%" + (next_char.decode("ascii")
                          if next_char in (b"!", b"=", b"@") else "")
            close = b"%>"
        close_at = raw.find(close, construct_start + len(tag))
        # unclosed construct (closing token never found) runs to end of file
        end = length if close_at == -1 else close_at + len(close)
        spans.append((construct_start, end, tag))
        i = end
    return spans


def _anchor_outside_comments(raw: bytes, needle: bytes):
    """Return the byte offset where the line holding the first NEEDLE outside an
    XML comment begins, or None when every occurrence is commented out.

    Logic: scans successive matches of `needle`, and for each counts open vs.
    close comment markers before it — balanced counts means the position is
    live text, not inside a comment.

    @param raw: the XML bytes to search (bytes)
    @param needle: the byte string to find (bytes)
    @return: the offset of the start of that match's line, or None (int | None)
    """
    offset = -1
    while True:
        offset = raw.find(needle, offset + 1)
        if offset < 0:
            return None
        # everything before this match, to count comment markers against
        before = raw[:offset]
        # balanced "<!--"/"-->" counts before this point mean it sits in live text, not inside an
        # open comment
        if before.count(b"<!--") == before.count(b"-->"):
            return raw.rfind(b"\n", 0, offset) + 1        # start of that line


def _under_root(root: str, path: str):
    """Return `path` with the webroot prefix stripped, or None when it is not under root.

    @param root: the normalized webroot, repo-relative; empty means the whole
        repo, so every path qualifies (str)
    @param path: a repo-relative file path to test (str)
    @return: `path` with the "<root>/" prefix removed, or None when `path` is
        not under `root` (str | None)
    """
    if not root:
        return path
    # collapse "." and ".." segments before comparing with the prefix
    normalized = posixpath.normpath(path)
    prefix = root + "/"
    return normalized[len(prefix):] if normalized.startswith(prefix) else None


def _webroot_url(file_path: str, root: str) -> str:
    """Return the context-relative URL (leading "/") the container resolves `file_path` under.

    @param file_path: a repo-relative file path, already known to be under `root` (str)
    @param root: the normalized webroot `file_path` is resolved against (see _norm_webroot) (str)
    @return: the context-relative URL, leading "/" (str)
    """
    return "/" + _under_root(root, file_path)


def _root_join(root: str, tail: str) -> str:
    """Return a repo-relative path for something under the webroot, never a
    spurious leading "./".

    @param root: the normalized webroot; "" or "." both mean the repo root itself (str)
    @param tail: the path under the webroot, e.g. "WEB-INF/includes/..." (str)
    @return: `tail` unchanged when `root` is the repo root, else "<root>/<tail>" (str)
    """
    # treats "." the same as "": every real caller passes an already-normalized root from
    # _norm_webroot() (which never returns a bare "."), but this guards the promise regardless of
    # what is passed
    return tail if root in ("", ".") else f"{root}/{tail}"


def _encoding_gate(fragment: bytes, files: list, raws: dict, repo: Path,
                   root: str) -> dict:
    """Prove the non-ASCII shared fragment decodes identically in the new .jspf as
    it did in every member page, or refuse with the reason on the surface.

    Logic: checks the fragment is valid UTF-8, then that every member page
    provably decodes as UTF-8, then that *.jspf is (or can be made) declared
    UTF-8 in web.xml — verified when already declared, added to the change set
    when absent, refused when anything conflicts.

    @param fragment: the candidate shared block's bytes (bytes)
    @param files: the member pages' repo-relative paths (list[str])
    @param raws: each member file's raw bytes, keyed by its path (dict[str, bytes])
    @param repo: the repository root (Path)
    @param root: the normalized webroot (see _norm_webroot) (str)
    @return: {"ok": True, "web_xml": <edit-or-None>, "note": <str>} when proven
        safe, else {"ok": False, "reason": <str>} (dict)
    """
    try:
        fragment.decode("utf-8")
    except UnicodeDecodeError:
        return {"ok": False,
                "reason": "the identical block carries bytes that are not "
                          "valid UTF-8 — no encoding declaration can make "
                          "the shared fragment decode them safely; needs "
                          "human-reviewed adaptation"}
    # web.xml always lives at the webroot's own WEB-INF, regardless of this fragment's path
    web_xml_p = repo / root / "WEB-INF" / "web.xml"
    # None when the web app has no web.xml at all
    web_raw = web_xml_p.read_bytes() if web_xml_p.exists() else None
    # no web.xml means no declared jsp-property-groups to match against
    groups = _web_xml_groups(web_raw) if web_raw is not None else []

    for file_path in files:
        url = _webroot_url(file_path, root)
        encoding = _page_encoding_of(raws[file_path], url, groups)
        if encoding is None:
            return {"ok": False,
                    "reason": f"the identical block carries non-ASCII bytes "
                              f"outside JSP comments and {file_path} declares no "
                              f"page encoding (no pageEncoding directive, "
                              f"no covering jsp-property-group) — the "
                              f"container reads it as ISO-8859-1, so the "
                              f"same bytes would decode differently in a "
                              f"UTF-8 .jspf; refusing"}
        if not _is_utf8_name(encoding):
            return {"ok": False,
                    "reason": f"the identical block carries non-ASCII bytes "
                              f"and {file_path} decodes as {encoding} — moving them into "
                              f"a UTF-8 .jspf would change what renders; "
                              f"needs human-reviewed adaptation"}

    # every encoding any group declares specifically for *.jspf files
    jspf_encs = {encoding for patterns, encoding in groups
                 if encoding and any(p == "*.jspf" for p in patterns)}
    if jspf_encs:
        # every declared *.jspf encoding must agree on UTF-8, not just one of several
        if all(_is_utf8_name(e) for e in jspf_encs):
            return {"ok": True, "web_xml": None,
                    "note": "non-ASCII fragment proven safe: web.xml "
                            "already declares *.jspf → UTF-8 and every "
                            "member page decodes as UTF-8 (verified)"}
        return {"ok": False,
                "reason": f"web.xml declares *.jspf → "
                          f"{', '.join(sorted(jspf_encs))} — adding a "
                          f"UTF-8 group would conflict with the existing "
                          f"declaration; resolve web.xml first"}

    if web_raw is None:
        return {"ok": False,
                "reason": "the identical block carries non-ASCII bytes and "
                          "the web app has no WEB-INF/web.xml to declare "
                          "*.jspf → UTF-8 in — create one (or make the "
                          "bytes ASCII) first"}
    # preserve web.xml's own line-ending style when splicing in the new block
    uses_crlf = b"\r\n" in web_raw
    anchor_offset = _anchor_outside_comments(web_raw, b"</jsp-config>")
    block = _JSPF_GROUP_INNER
    if anchor_offset is None:
        anchor_offset = _anchor_outside_comments(web_raw, b"</web-app>")
        block = _JSPF_GROUP_WRAPPED
    if anchor_offset is None:
        return {"ok": False,
                "reason": "web.xml has no </jsp-config> or </web-app> "
                          "anchor to add the *.jspf property group at — "
                          "declare *.jspf → UTF-8 by hand, then re-run"}
    if uses_crlf:
        block = block.replace(b"\n", b"\r\n")
    # splice the new jsp-property-group in just before the anchor tag
    new_raw = web_raw[:anchor_offset] + block + web_raw[anchor_offset:]
    return {"ok": True,
            "web_xml": {"file": _root_join(root, "WEB-INF/web.xml"),
                        "old": web_raw, "new": new_raw},
            "note": "non-ASCII fragment proven safe: every member page "
                    "decodes as UTF-8, and this change set ADDS the "
                    "*.jspf → UTF-8 jsp-property-group to web.xml"}


def plan_merge_jsp(cluster: dict, repo: Path, webroot) -> dict:
    """Plan a JSP consolidation: locate the identical common block across every
    cluster member, prove it is safe to extract, and describe the include-based
    merge. Writes nothing.

    Logic: validates members and webroot, grows a byte-identical window around
    every anchor simultaneously, shrinks it to a JSP top-level boundary, then
    refuses on any instance-specific content (a relative include, non-ASCII
    bytes a .jspf cannot safely inherit) before emitting the plan.

    @param cluster: one similarity cluster — "id" plus "members", each member a
        dict carrying "file", "line", "anchor" (dict)
    @param repo: the repository root (Path)
    @param webroot: the web app root the include path is relative to; None or
        "" is refused rather than guessed (str | None)
    @return: {"ok": True, "cluster_id", "kind" ("jsp-include"), "shared_module",
        "fragment", "include_line", "edits", "span_lines", "web_xml",
        "encoding_note", "members", ...} when a safe merge is found, else
        {"ok": False, "reason": <str>} (dict)
    """
    repo = Path(repo)
    # every member's file path, cluster order preserved
    files = [member["file"] for member in cluster["members"]]
    # any member whose extension is not .jsp/.jspf
    bad_ext = [file_path for file_path in files if not file_path.endswith(_JSP_EXT)]
    if bad_ext:
        return {"ok": False,
                "reason": f"JSP consolidation takes .jsp/.jspf members only; "
                          f"got {bad_ext!r}"}
    if webroot is None or webroot == "":
        return {"ok": False,
                "reason": "JSP consolidation needs --webroot (the web app "
                          "root the include path is relative to, e.g. "
                          "--webroot webapp) — refusing to guess"}
    root = _norm_webroot(webroot)
    # any member not living under the declared webroot
    outside = [file_path for file_path in files if _under_root(root, file_path) is None]
    if outside:
        return {"ok": False,
                "reason": f"{count_word(len(outside), 'member', 'members')} "
                          f"outside the declared webroot "
                          f"{webroot!r}: {outside!r}"}

    texts = {}
    raws = {}
    # de-duplicated: a cluster may list the same file more than once
    for file_path in set(files):
        path = repo / file_path
        if not path.exists():
            return {"ok": False, "reason": f"member file missing: {file_path}"}
        raw = path.read_bytes()
        if _EXOTIC_EOL.search(raw):
            return {"ok": False,
                    "reason": f"{file_path} contains an unusual line terminator "
                              f"(lone CR, VT/FF, or U+0085/U+2028/U+2029) — "
                              f"the scan's line numbering and this merge's "
                              f"would disagree; refusing rather than "
                              f"mis-anchoring"}
        raws[file_path] = raw
        texts[file_path] = _lines(raw)

    anchors = []
    for member in cluster["members"]:
        # scan reports 1-based line numbers; this module indexes 0-based
        anchor_line_index = int(member["line"]) - 1
        lines_of_file = texts[member["file"]]
        if not (0 <= anchor_line_index < len(lines_of_file)):
            return {"ok": False,
                    "reason": f"anchor line {member['line']} out of range for "
                              f"{member['file']} ({len(lines_of_file)} "
                              f"{count_word(len(lines_of_file), 'line', 'lines')})"}
        anchors.append((member, anchor_line_index))

    # the first member stands in as the reference copy for byte comparison
    reference_member, reference_anchor_line_index = anchors[0]
    reference = texts[reference_member["file"]]
    # every OTHER member's anchor line must match the reference byte-for-byte
    if any(texts[member["file"]][anchor_line_index] != reference[reference_anchor_line_index] for member, anchor_line_index in anchors[1:]):
        return {"ok": False,
                "reason": "the copies are not byte-identical at their "
                          "anchor lines — they have drifted apart; v1 "
                          "consolidates only byte-identical blocks "
                          "(human-reviewed adaptation first)"}

    def all_equal(offset: int) -> bool:
        """Return whether every member's line at `offset` from its own anchor is
        byte-identical. Closes over `anchors` and `texts` from the enclosing plan.

        @param offset: lines from each member's own anchor; negative is upward,
            positive is downward (int)
        @return: True when every member has a line there and all of them match (bool)
        """
        probe = None
        for member, anchor_line_index in anchors:
            lines_of_file = texts[member["file"]]
            offset_line_index = anchor_line_index + offset
            # offset must still land inside this member's own line count
            if not (0 <= offset_line_index < len(lines_of_file)):
                return False
            if probe is None:
                # the first member's line seeds the value every other member must match
                probe = lines_of_file[offset_line_index]
            elif lines_of_file[offset_line_index] != probe:
                return False
        return True

    up = 0
    # grow the window upward while every member still agrees one line further up
    while all_equal(-(up + 1)):
        up += 1
    down = 0
    # then grow the window downward the same way
    while all_equal(down + 1):
        down += 1

    # The include point must sit at JSP TOP LEVEL in every member — a
    # directive inside an open <%! / <% / <%= / <%-- is literal Java to
    # Jasper (mid-construct include boundaries are NOT legal — the
    # directive would ride into the servlet as Java). Shrink the window start DOWN toward
    # the anchor until every member starts top-level; if no such line
    # exists, refuse in plain words.
    # two per-file lookup tables built together below: each file's line byte-offsets, and each
    # file's construct spans
    line_offs, spans_of = {}, {}
    for file_path in set(files):
        offs = [0]
        for ln in texts[file_path]:
            # running byte offset of the start of each line, needed to bisect construct spans
            offs.append(offs[-1] + len(ln))
        line_offs[file_path] = offs
        spans_of[file_path] = _construct_spans(raws[file_path])

    def _construct_at_start(rows_above_anchor):
        """Return the (file, tag) of the construct enclosing the window's start line,
        `rows_above_anchor` rows above the anchor, in whichever member hits one first — or None.

        Logic: for each member, finds the byte offset of that line, then bisects
        that file's construct spans to the one that would contain it, and checks
        the offset is strictly inside it rather than merely at or past its start.

        @param rows_above_anchor: lines above each member's own anchor to test, non-negative (int)
        @return: (file, tag) of the first member whose line there falls inside an
            open construct, or None when no member is blocked (tuple[str, str] | None)
        """
        import bisect
        for member, anchor_line_index in anchors:
            file_path = member["file"]
            # byte offset of the line `rows_above_anchor` rows above this member's own anchor
            offset = line_offs[file_path][anchor_line_index - rows_above_anchor]
            spans = spans_of[file_path]
            # index of the last span starting at or before that offset -- the only one that could
            # contain it
            span_index = bisect.bisect_right(spans, (offset, float("inf"))) - 1
            # true only when the offset sits strictly inside that span, not merely at or after its
            # start
            if span_index >= 0 and spans[span_index][0] < offset < spans[span_index][1]:
                return file_path, spans[span_index][2]
        return None
    blocked = _construct_at_start(up)
    # shrink the window's start back toward the anchor until no member's start sits inside an open
    # construct
    while blocked and up > 0:
        up -= 1
        blocked = _construct_at_start(up)
    if blocked:
        return {"ok": False,
                "reason": f"the include point would sit inside an open "
                          f"{blocked[1]} block in {blocked[0]} — Jasper "
                          f"treats a directive there as literal Java, not "
                          f"an include (both pages would 500). The whole "
                          f"identical window is mid-construct; a directive "
                          f"is only honored at JSP top level, so this "
                          f"cluster needs a human re-cut"}

    # total window size: the anchor line itself, plus however far it grew each way
    length = up + 1 + down
    if length < MIN_LINES:
        return {"ok": False,
                "reason": f"the byte-identical common block around the "
                          f"anchors is too small ({length} "
                          f"{count_word(length, 'line', 'lines')}, "
                          f"minimum {MIN_LINES}) — not a consolidation, "
                          f"refusing"}

    spans = []      # (file, start, end) 0-based half-open, per member
    for member, anchor_line_index in anchors:
        spans.append({"file": member["file"], "anchor": member["anchor"],
                      # half-open [start, end) span this member's copy occupies: the anchor, widened
                      # by the grown window
                      "start": anchor_line_index - up, "end": anchor_line_index + down + 1})
    per_file = {}
    for s in spans:
        # group spans by file: create this file's bucket on first sight, then append to it
        per_file.setdefault(s["file"], []).append(s)
    for file_path, spans_for_file in per_file.items():
        # sort this file's spans by where each starts, so adjacent spans can be compared pairwise
        # next
        spans_for_file.sort(key=lambda s: s["start"])
        # walk consecutive span pairs, sorted by start, to detect overlap within the same file
        for earlier, later in zip(spans_for_file, spans_for_file[1:]):
            if later["start"] < earlier["end"]:
                return {"ok": False,
                        "reason": f"two grown spans overlap in {file_path} "
                                  f"({earlier['start']}-{earlier['end']} and "
                                  f"{later['start']}-{later['end']}) — the anchors "
                                  f"do not denote separate copies; refusing"}

    # the shared block's bytes: the grown window, read from the reference copy
    fragment = b"".join(reference[reference_anchor_line_index - up: reference_anchor_line_index + down + 1])
    # a RELATIVE nested include resolves against the file it is WRITTEN in —
    # moving that text into WEB-INF/includes/ would silently repoint it.
    # Context-relative ("/...") nested includes are location-independent.
    # Both quote styles are legal in JSP directives.
    if re.search(rb"""<%@\s*include\s+file\s*=\s*["'](?!/)""", fragment):
        return {"ok": False,
                "reason": "the identical block contains a relative "
                          "<%@ include %> path, which would point somewhere "
                          "else once the block moves into WEB-INF/includes/ "
                          "— needs human-reviewed adaptation first"}
    # The fragment file's ENCODING is resolved separately by the container:
    # non-ASCII bytes outside translation-stripped JSP comments could decode
    # differently in the new .jspf than they did in the pages. This is
    # handled as a PROOF, not a blanket refusal: the fragment must be valid
    # UTF-8, every member page must
    # provably decode as UTF-8, and *.jspf must be declared UTF-8 — verified
    # when web.xml already says so, ADDED inside the reviewable change set
    # when absent, refused when anything conflicts.
    web_xml_edit = None
    encoding_note = ""
    # judge non-ASCII-ness on code only; bytes inside a JSP comment never reach rendered output
    stripped = re.sub(rb"<%--.*?--%>", b"", fragment, flags=re.S)
    if b"<%--" in stripped or b"--%>" in stripped:
        stripped = fragment      # comment spans the boundary: judge it all
    if not stripped.isascii():
        # de-duplicated, order-stable file list for the encoding proof
        gate = _encoding_gate(fragment, sorted(set(files)), raws, repo,
                              root)
        if not gate["ok"]:
            return {"ok": False, "reason": gate["reason"]}
        web_xml_edit = gate["web_xml"]
        encoding_note = gate["note"]
    cluster_id = cluster["id"]
    shared_rel = _root_join(root, f"WEB-INF/includes/ambit-shared-{cluster_id}.jspf")
    shared_p = repo / shared_rel
    if shared_p.exists() and shared_p.read_bytes() != fragment:
        return {"ok": False,
                "reason": f"a DIFFERENT shared fragment already exists at "
                          f"{shared_rel} — refusing to overwrite it"}
    context_path = f"/WEB-INF/includes/ambit-shared-{cluster_id}.jspf"
    # the include line replaces the whole span, so it inherits the EOL of
    # the span's LAST line (none at EOF)
    include_line = (f'<%@ include file="{context_path}" %>'.encode("ascii")
                    + _eol_of(reference[reference_anchor_line_index + down]))

    return {"ok": True, "cluster_id": cluster_id, "kind": "jsp-include",
            "shared_module": shared_rel, "fragment": fragment,
            "include_line": include_line, "edits": spans,
            "span_lines": length,
            "web_xml": web_xml_edit, "encoding_note": encoding_note,
            "members": [{"anchor": s["anchor"], "file": s["file"],
                         # human-readable member name: the anchor's trailing "::"-segment
                         "name": s["anchor"].split("::")[-1]}
                        for s in spans]}


def apply_merge_jsp(plan: dict, repo: Path) -> dict:
    """Write the shared fragment, then replace every member's span with the
    include line. Bytes in, bytes out: nothing re-encoded, nothing re-terminated.

    @param plan: a plan from plan_merge_jsp (dict)
    @param repo: the repository root (Path)
    @return: {"patch": <unified diff text covering every file touched>} (dict)
    """
    repo = Path(repo)
    diffs = []
    shared_p = repo / plan["shared_module"]
    shared_p.parent.mkdir(parents=True, exist_ok=True)
    shared_p.write_bytes(plan["fragment"])
    # diff against nothing: the shared fragment file is newly created
    diffs.append("".join(difflib.unified_diff(
        [], plan["fragment"].decode("utf-8", "replace")
        .splitlines(keepends=True),
        fromfile="/dev/null", tofile=f"b/{plan['shared_module']}")))

    per_file = {}
    for edit in plan["edits"]:
        # group edits by file so each file is rewritten once with all its spans applied
        per_file.setdefault(edit["file"], []).append(edit)
    for file_path, edits in per_file.items():
        path = repo / file_path
        old = path.read_bytes()
        lines = _lines(old)
        # apply edits back-to-front so an earlier replacement never shifts a later span's own
        # indices
        for edit in sorted(edits, key=lambda edit: edit["start"], reverse=True):
            # collapse the whole span down to the single include line
            lines[edit["start"]:edit["end"]] = [plan["include_line"]]
        new = b"".join(lines)
        path.write_bytes(new)
        # unified diff of this file's before/after, folded into the returned patch
        diffs.append("".join(difflib.unified_diff(
            old.decode("utf-8", "replace").splitlines(keepends=True),
            new.decode("utf-8", "replace").splitlines(keepends=True),
            fromfile=f"a/{file_path}", tofile=f"b/{file_path}")))
    web_xml_edit = plan.get("web_xml")
    if web_xml_edit:
        # the *.jspf property group ships INSIDE this same change set
        path = repo / web_xml_edit["file"]
        old = path.read_bytes()
        path.write_bytes(web_xml_edit["new"])
        # same before/after diff, for the web.xml property-group edit
        diffs.append("".join(difflib.unified_diff(
            old.decode("utf-8", "replace").splitlines(keepends=True),
            web_xml_edit["new"].decode("utf-8", "replace").splitlines(keepends=True),
            fromfile=f'a/{web_xml_edit["file"]}', tofile=f'b/{web_xml_edit["file"]}')))
    return {"patch": "\n".join(diffs)}


def expansion_equivalent(plan: dict, repo: Path, originals: dict):
    """Prove splicing the fragment back over every include line reproduces each
    original file byte-for-byte — what Jasper's static include does at
    translation time.

    @param plan: a plan from plan_merge_jsp (dict)
    @param repo: the repository root, after apply_merge_jsp has run (Path)
    @param originals: each edited file's pre-merge bytes, keyed by its path (dict[str, bytes])
    @return: (True, a summary message) when every file re-expands correctly,
        else (False, the reason) (tuple[bool, str])
    """
    repo = Path(repo)
    fragment_path = repo / plan["shared_module"]
    # the fragment file must still exist and still hold exactly the planned bytes
    if not fragment_path.exists() or fragment_path.read_bytes() != plan["fragment"]:
        return False, f"shared fragment missing or altered: " \
                      f"{plan['shared_module']}"
    web_xml_edit = plan.get("web_xml")
    # when the plan edited web.xml, that edit must still be in place too
    if web_xml_edit and (repo / web_xml_edit["file"]).read_bytes() != web_xml_edit["new"]:
        return False, f'{web_xml_edit["file"]}: the *.jspf property-group edit is ' \
                      f'missing or altered — the encoding proof does not hold'
    checked = 0
    # de-duplicated, order-stable list of every file the plan touched
    for file_path in sorted({e["file"] for e in plan["edits"]}):
        edited = (repo / file_path).read_bytes()
        # re-inflate the include line back into the shared block, as Jasper's static include would
        # at translation time
        expanded = edited.replace(plan["include_line"], plan["fragment"])
        if expanded != originals[file_path]:
            return False, f"{file_path}: expansion does NOT reproduce the original " \
                          f"bytes — refusing to call this a merge"
        checked += 1
    # short fingerprint of the fragment, for the human-readable summary only
    fingerprint = hashlib.sha1(plan["fragment"]).hexdigest()[:12]
    return True, (f"{checked}/{checked} "
                  f"{count_word(checked, 'file', 'files')} byte-identical after "
                  f"expansion · fragment {plan['span_lines']} "
                  f"{count_word(plan['span_lines'], 'line', 'lines')} "
                  f"sha1 {fingerprint}")
