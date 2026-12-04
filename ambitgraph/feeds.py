"""The feed reader: one operator-declared JSON snapshot per feed block,
read fail-closed at BLOCK scope.

This reader NEVER raises (the same never-raises promise portal._rows makes
and for the same reason: one broken artifact must never take the whole
cockpit build down). Every failure becomes an honest per-feed verdict the
renderer prints with its reason named.

Freshness is judged from the feed's OWN ``generated_at`` stamp, never the
file's mtime: a copied or restored file keeps its stale mtime, while a
stamp travels with the data. A stamp that is absent, unparseable, or
carries no UTC offset reads as UNREADABLE — never guessed.

Config problems (a malformed block) are not this module's plane: portal.py
refused those at load. The two failure planes never share a code path.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

from .explain import count_word

# A feed is a small ops snapshot. Anything bigger is some other artifact
# arriving by mistake, and rendering it would blow the page-weight budget
# — refused at block scope, size named.
FEED_MAX_BYTES = 1_000_000

# A stamp up to this far in the future reads as clock skew (fresh, age 0);
# beyond it, the feed's clock is treated as disagreeing with this machine's,
# and the verdict says so instead of claiming fresh.
FUTURE_SKEW_TOLERANCE_MINUTES = 1.0


def _verdict(state, reason=None, generated_at=None, age_minutes=None,
             data=None, path=""):
    """Return one feed's verdict, in the shape every caller reads uniformly.

    @param state: the verdict's kind — "fresh", "stale", or "unreadable" (str)
    @param reason: why the verdict is not plain "fresh", or None when it is (str or None)
    @param generated_at: the feed's own generated_at stamp, or None when never read (str or None)
    @param age_minutes: the feed's age in minutes, or None when never computed (int or None)
    @param data: the feed's parsed JSON body, or None when unreadable (dict or None)
    @param path: the feed file's path (str or Path)
    @return: the verdict as a dict with keys state, reason, generated_at,
             age_minutes, data, path (dict)
    """
    return {"state": state, "reason": reason, "generated_at": generated_at,
            "age_minutes": age_minutes, "data": data, "path": str(path)}


def _read_one(raw_path: str, base_dir: Path, stale_after) -> dict:
    """Return one feed's verdict: fresh, stale, or unreadable.
    Logic: resolves the path, checks the size cap, parses the JSON, then
    reads and judges the feed's own generated_at stamp against stale_after.

    @param raw_path: the feed file's path as the portal block declared it (str)
    @param base_dir: the directory a relative raw_path resolves against (Path)
    @param stale_after: minutes after which the feed reads as stale,
           or None to never mark stale (number or None)
    @return: the verdict dict _verdict builds (dict)
    """
    p = Path(raw_path)                            # p: the feed file's path, made absolute below when relative
    if not p.is_absolute():
        p = base_dir / p
    try:
        size = p.stat().st_size
    except (OSError, ValueError) as e:
        # ValueError too: a NUL byte in a declared path raises it from
        # stat() itself — loader-accepted config can reach here, and a
        # path problem is a feed-file problem.
        return _verdict("unreadable",
                        f"the feed file cannot be read ({e})", path=p)
    if size > FEED_MAX_BYTES:
        return _verdict(
            "unreadable",
            f"the feed file is {size} {count_word(size, 'byte', 'bytes')} — over the {FEED_MAX_BYTES}"
            f"-byte cap a feed snapshot may occupy", path=p)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))  # reads, then parses the text as JSON
    except OSError as e:
        return _verdict("unreadable",
                        f"the feed file cannot be read ({e})", path=p)
    except Exception as e:
        # Broad on purpose (same rationale as portal._rows): ValueError is
        # only the parse error json names — a deeply nested file raises
        # RecursionError, and the never-raises promise must not depend on a
        # list of exception types someone has to keep complete.
        return _verdict("unreadable",
                        f"invalid JSON ({type(e).__name__}: {e})", path=p)
    if not isinstance(data, dict):
        return _verdict("unreadable",
                        "the feed is not a JSON object at the top level",
                        path=p)
    gen = data.get("generated_at")
    if not isinstance(gen, str) or not gen:
        return _verdict(
            "unreadable",
            "the feed carries no generated_at stamp — freshness cannot "
            "be judged, and a feed whose age is unknowable is unreadable "
            "by the fail-closed law", path=p)
    try:
        dt = datetime.fromisoformat(gen)
    except ValueError:
        return _verdict("unreadable",
                        f"generated_at {gen!r} is not an ISO-8601 stamp",
                        path=p)
    if dt.tzinfo is None:
        return _verdict(
            "unreadable",
            f"generated_at {gen!r} carries no UTC offset — a naive stamp "
            f"is read as unreadable, never guessed", path=p)
    try:
        # minutes between now and the stamp; negative when the stamp is in the future
        age = (datetime.now(timezone.utc)
               - dt.astimezone(timezone.utc)).total_seconds() / 60.0
    except (ValueError, OverflowError):
        # A year-0001/9999 stamp with the offset in the overflowing
        # direction raises OverflowError from astimezone — a stamp the
        # reader cannot place in time is unreadable, never a crash.
        return _verdict(
            "unreadable",
            f"generated_at {gen!r} is outside the range this reader can "
            f"judge", path=p)
    if age < -FUTURE_SKEW_TOLERANCE_MINUTES:
        # A future stamp is its OWN case (mirrors shell._library_freshness)
        # — never silently clamped into "fresh" because
        # the arithmetic came out negative. STALE, not unreadable: the
        # data still renders, and on an alarm-declaring block the stale
        # escalation fires — a lying clock cannot clear an alarm. The
        # one-minute tolerance keeps ordinary NTP-class skew between the
        # feed-writing host and this machine from reading as a lie.
        mins = int(-age)                      # mins: the future stamp's distance, in whole minutes
        return _verdict(
            "stale",
            f"stamped {mins} {count_word(mins, 'minute', 'minutes')} in the "
            f"future — this feed's clock disagrees with this machine's",
            generated_at=gen, age_minutes=0, data=data, path=p)
    age_minutes = max(0, int(age))        # floors a tolerated small future-skew age to zero
    if stale_after is not None and age > stale_after:
        return _verdict(
            "stale",
            f"generated {age_minutes} "
            f"{count_word(age_minutes, 'minute', 'minutes')} ago — older than the "
            f"declared {stale_after}-minute window",
            generated_at=gen, age_minutes=age_minutes, data=data, path=p)
    return _verdict("fresh", generated_at=gen, age_minutes=age_minutes,
                    data=data, path=p)


def read_feeds(portal) -> dict:
    """Return every enabled feed block's verdict, keyed by feed id.
    Logic: resolves each feed's path against the portal's own directory,
    reads it through _read_one, and never lets one feed's failure drop another's.

    @param portal: the loaded portal config, or None (object or None)
    @return: {feed id: verdict}, one entry per feed block that is enabled (dict)
    """
    out = {}
    if portal is None:
        return out
    # portal.json's own directory, or "." when portal carries no path
    base_dir = (Path(portal.path).resolve().parent
                if portal.path else Path("."))
    for b in portal.panels:                      # b: one feed block as portal.json declares it
        if b.get("kind") != "feed" or b.get("enabled") is False:
            continue
        try:
            out[b["id"]] = _read_one(b["path"], base_dir,  # this block's id and declared path
                                     b.get("stale_after_minutes"))
        except Exception as e:
            # the never-raises promise is structural, not a list of exception
            # types _read_one remembered to catch: an exception such as
            # RecursionError or OverflowError can escape its inner guards and
            # would otherwise take the whole cockpit build down with it; here
            # it becomes this one feed's honest verdict while every other
            # block still gets its own
            out[b["id"]] = _verdict(
                "unreadable",
                f"the feed reader itself failed "
                f"({type(e).__name__}: {e})", path=b.get("path", ""))
    return out
