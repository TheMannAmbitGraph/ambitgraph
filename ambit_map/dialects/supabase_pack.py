"""ambit_map/dialects/supabase_pack.py -- the Supabase dialect pack. Reads
supabase client call sites (.from / .rpc / .storage.from) out of JS/TS/Python
source text handed to it (read-only). LITERAL NAMES ONLY: a template
literal, an f-string or a variable is an UnknownSite, never a fact. This
pack performs NO join -- it does not know which tables this repo defines;
library.py joins its refs against the model. No file I/O, no platform code,
and nothing here ever opens a network connection to any Supabase project.
"""
import re

from . import contract
from .. import registry as reg

NAME = "supabase_pack"
VERSION = "2"

BLIND = (reg.SUPABASE_BLIND_LOCAL, reg.SUPABASE_BLIND_PYTHON,
         reg.SUPABASE_BLIND_RLS, reg.SUPABASE_BLIND_NEVER_CONNECTS,
         reg.SUPABASE_BLIND_REALTIME)
_JS_EXT = (".js", ".jsx", ".ts", ".tsx")
_PY_EXT = (".py",)
_EXT = _JS_EXT + _PY_EXT
API_FROM = "supabase.from"
API_RPC = "supabase.rpc"
API_STORAGE = "supabase.storage.from"
CHAIN_WINDOW = 400          # characters of chain read after .from(...) closes

# ONE NOTE FOR EVERY `re.compile(...)` CONSTANT IN THIS FILE: each builds its pattern once at import
# and decides nothing at run time. Their group(1) splits into TWO ROLES and the difference matters:
# in the three CALL-SITE patterns it is the receiver, which `_is_client` then judges, so those find
# candidates and the gate decides; in the two CLIENT-DECLARATION patterns it is the declared name,
# which BUILDS the gate's own set and is never judged by it. Only CREATE_PY_RE anchors to a line
# start, and that is a re.M detail rather than a claim about statements: the JS pattern matches a
# const declaration, which is equally statement-initial, and simply does not need the anchor.
#
# The three call shapes this pack reads: <client>.from(, <client>.rpc(, <client>.storage.from(
FROM_RE    = re.compile(r'\b([A-Za-z_$][\w$]*)\s*\.\s*from\s*\(')
RPC_RE     = re.compile(r'\b([A-Za-z_$][\w$]*)\s*\.\s*rpc\s*\(')
STORAGE_RE = re.compile(r'\b([A-Za-z_$][\w$]*)\s*\.\s*storage\s*\.\s*from\s*\(')
# The two ways a file declares a client of its own, one per language
CREATE_JS_RE = re.compile(
    r'\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:await\s+)?createClient\s*\(')
CREATE_PY_RE = re.compile(
    r'^[ \t]*([A-Za-z_]\w*)\s*(?::[^=\n]+)?=\s*(?:await\s+)?create_client\s*\(', re.M)
# The chain verb that says whether a .from() reads or writes; group(1) keys _OP_FOR just below
VERB_RE = re.compile(r'\.\s*(select|insert|upsert|update|delete)\s*\(')
_OP_FOR = {"select": "read", "insert": "write", "upsert": "write",
           "update": "write", "delete": "write"}
_CLIENT_MARK = "supabase"
_CHAIN_CONTINUES = ".),"

# Realtime channel table refs --
# `<client>.channel(...).on('postgres_changes', {..., table: 'name'})`.
# JS/TS only (SUPABASE_BLIND_REALTIME says so) -- the Python client's
# equivalent is a differently-named method (on_postgres_changes), not this
# same call shape, and adding it is out of scope here.
CHANNEL_RE = re.compile(r'\b([A-Za-z_$][\w$]*)\s*\.\s*channel\s*\(')
# The "two-view" bound-variable style: `const ch = supabase.channel('x');`
# followed, possibly much later, by `ch.on('postgres_changes', ...)` as its
# own statement -- the same two-hop binding discipline _bound_names already
# applies one level up (a client name), one hop further down the chain (a
# channel name).
CHANNEL_BIND_RE = re.compile(
    r'\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:await\s+)?'
    r'([A-Za-z_$][\w$]*)\s*\.\s*channel\s*\(')
# Any `<name>.on(` -- group(1) is checked against the CHANNEL names, not the client names, because
# this is one hop further down the chain than every other pattern here
ON_RE = re.compile(r'\b([A-Za-z_$][\w$]*)\s*\.\s*on\s*\(')
POSTGRES_CHANGES = "postgres_changes"
# The `table:` KEY only, never its value: the value is read as a literal afterwards, so a computed
# value is seen and reported rather than pattern-matched into a table name
TABLE_KEY_RE = re.compile(r'\btable\s*:\s*')
API_REALTIME = "realtime"
# op is a FIXED "read", never taken off a verb the way .from()'s chain is:
# a postgres_changes subscription observes a table's change stream and
# never writes through this call. SUPABASE_BLIND_REALTIME states this
# choice for the reader too.
REALTIME_OP = "read"

# NOTE on `.fromEntries` / `.fromCharCode`: FROM_RE requires `(` immediately
# after optional whitespace following `from`, so `Object.fromEntries(` and
# `String.fromCharCode(` can never match. No extra guard needed.


def detect(probe):
    """Return whether the scanned project uses Supabase at all.
    Logic: any ONE of three signals suffices -- the JS client in a package.json, the
    Python client in a requirements.txt or pyproject.toml, or a `supabase/`
    directory, which is the migrations folder the CLI creates.

    @param probe: the read-only project probe (Probe)
    @return: True when any one signal is present (bool)
    """
    js = contract.probe_js_deps(probe)
    if "@supabase/supabase-js" in js or "supabase" in js:
        return True
    if "supabase" in contract.probe_py_deps(probe):
        return True
    return contract.probe_has_dir_named(probe, "supabase")


def _bound_names(code_only):
    """Return the names this file itself bound to a supabase client.

    @param code_only: the source with non-code AND string bodies blanked (str)
    @return: the declared client names, from createClient(...) in JS/TS and create_client(...) in
             Python (set of str)
    """
    # both patterns' group(1) is the declared name; the two are alternatives, not stages, and a file
    # in either language contributes through whichever one matches
    bound = set(m.group(1) for m in CREATE_JS_RE.finditer(code_only))
    bound.update(m.group(1) for m in CREATE_PY_RE.finditer(code_only))
    return bound


def _is_client(name, bound):
    """Return whether a call's receiver is a supabase client.
    Logic: accepts a name this file declared as a client, or one whose own name begins
    with "supabase", which is the near-universal import name.

    @param name: the receiver identifier read off the call site (str)
    @param bound: the client names this file declared, from _bound_names (set of str)
    @return: True when the receiver may be treated as a client (bool)
    """
    # the prefix test is CASE-INSENSITIVE and it is a PREFIX, never a substring: `supabaseAdmin`,
    # `SupabaseClient` and `SUPABASE` pass, while `Array`, `Object` and a name merely CONTAINING
    # supabase in its middle (`notSupabaseAtAll`) do not -- which is what SUPABASE_BLIND_LOCAL
    # discloses to a reader as "named 'supabase...'"
    return name in bound or name.lower().startswith(_CLIENT_MARK)

# WHY THE GATE IS LOAD-BEARING: without it, `Array.from(document.querySelectorAll('x'))`
# would produce an UnknownSite claiming a Supabase table name was built at
# runtime -- a confident lie about a plane it never touched. A missed
# client is a MISS (the safe direction) and is disclosed by
# reg.SUPABASE_BLIND_LOCAL.
#
# WHY .storage NEEDS NO OFFSET BOOKKEEPING: `supabase.storage.from('avatars')`
# matches FROM_RE with receiver `storage`, which satisfies neither
# `_is_client` clause, so the table lane skips it while STORAGE_RE
# (receiver `supabase`) claims it.


def _chain_tail(code_only, start):
    """Return the text of the method chain continuing the call that closed just before a position.
    Logic: scans forward and stops at the first ';', at the first newline whose next
    non-blank character does not continue a chain, or after CHAIN_WINDOW
    characters -- whichever comes first. Pure and total.

    @param code_only: the source with non-code and string bodies blanked (str)
    @param start: the offset just past the closing paren to scan from (int)
    @return: the chain text, empty when nothing follows (str)
    """
    # ONE NOTE FOR EVERY `code_only[...]` INDEX IN THIS FUNCTION AND IN _chained_on_open BELOW: the
    # indices are character offsets into the code-only text, which is the same LENGTH as `blanked`
    # by construction, so an offset taken here still points at the same character there. Every
    # `[i]` is a single character read and every `[a:b]` a slice of the chain text; none of them is
    # a lookup in a mapping.
    n = len(code_only)
    end = min(n, start + CHAIN_WINDOW)     # the window is a HARD stop, so a runaway chain cannot scan the file
    i = start
    while i < end:
        c = code_only[i]
        if c == ";":
            return code_only[start:i]     # a statement end always ends the chain
        if c == "\n":
            j = i + 1                     # j scans past this newline's leading blanks to the first real character
            while j < end and code_only[j] in " \t\r":
                j += 1
            if j >= end or code_only[j] not in _CHAIN_CONTINUES:
                return code_only[start:i]  # the next line does not continue the chain, so the chain ended here
        i += 1
    return code_only[start:end]           # ran out of window rather than finding an end, which is a MISS, not an error


def _name_at(blanked, m, uid, why, unknown):
    """Read one call's first literal argument, recording an unknown site when it cannot be read.
    Logic: an unterminated call records DIALECT_UNKNOWN_CALL; a non-literal first
    argument records `why`; either way the line comes back so the caller can skip
    without re-deriving it.

    @param blanked: the source with non-code blanked, string bodies intact -- the literal is read
                    from HERE, while `m` matched on the code-only text of identical length (str)
    @param m: the call-site match, whose end is just past the open paren (re.Match)
    @param uid: the scanned unit's id, for the unknown site (str)
    @param why: the registry sentence to record when the argument is not a literal (str)
    @param unknown: the unknown-site list this call APPENDS TO (list of UnknownSite)
    @return: (name, line) with name None when nothing could be read (tuple of str | None, int)
    """
    line = contract.line_of(blanked, m.start())
    open_idx = m.end() - 1
    args = contract.call_args(blanked, open_idx)
    if args is None:
        unknown.append(contract.UnknownSite(uid=uid, line=line,
                                             why=reg.DIALECT_UNKNOWN_CALL))
        return None, line
    name = contract.literal_string_arg(args)
    if name is None:
        unknown.append(contract.UnknownSite(uid=uid, line=line, why=why))
        return None, line
    return name, line


def _channel_vars(code_only, bound):
    """Return the local names this file bound to a realtime CHANNEL object.

    @param code_only: the source with non-code and string bodies blanked (str)
    @param bound: the client names this file declared, from _bound_names (set of str)
    @return: the channel variable names, e.g. `ch` from `const ch = supabase.channel('x')`,
             and only where the channel's own receiver passes _is_client (set of str)
    """
    out = set()
    for m in CHANNEL_BIND_RE.finditer(code_only):
        var_name, client_name = m.group(1), m.group(2)   # CHANNEL_BIND_RE's groups: the channel name, then its receiver
        if _is_client(client_name, bound):
            out.add(var_name)
    return out


def _chained_on_open(code_only, close_idx):
    """Find a `.on(` that chains directly onto a call that just closed.
    Logic: steps over whitespace and newlines only, requires a dot, then the two
    characters `on`, then an open paren -- so nothing but a genuine `.on(` matches.

    @param code_only: the source with non-code and string bodies blanked (str)
    @param close_idx: the offset just past the previous call's closing paren (int)
    @return: the open-paren index of the chained `.on(`, or -1 when nothing chains there (int)
    """
    # this is the INLINE-CHAIN view of a subscription written as one expression,
    # `<client>.channel(...).on('postgres_changes', ...)`; the bound-variable form is read elsewhere
    n = len(code_only)
    i = close_idx
    while i < n and code_only[i] in " \t\r\n":   # step over the gap, which may span lines
        i += 1
    if i >= n or code_only[i] != ".":
        return -1                         # something other than a dot follows, so nothing chains here
    i += 1
    while i < n and code_only[i] in " \t\r\n":
        i += 1
    if code_only[i:i + 2] != "on":        # the method name's first two characters; a longer name is not rejected HERE
        return -1
    i += 2
    while i < n and code_only[i] in " \t\r\n":
        i += 1
    # the open paren is what makes the name exactly `on`: a longer method such as `once(` reaches
    # this line with `i` on its third character, which is not "(", and is rejected here
    return i if i < n and code_only[i] == "(" else -1


def _walk_on_chain(code_only, blanked, on_open, uid, unknown, table_refs):
    """Record a TableRef for one `.on(` link and for every further link chained onto it.
    Logic: walks `.channel(...).on(...).on(...).on(...)` -- one channel with several
    postgres_changes filters -- because every link after the first is preceded by a
    `)` rather than an identifier, so neither caller would find it alone.

    @param code_only: the source with non-code and string bodies blanked (str)
    @param blanked: the same source with string bodies intact, where literals are read (str)
    @param on_open: the open-paren index of the first `.on(` in the chain (int)
    @param uid: the scanned unit's id, for any fact or unknown site (str)
    @param unknown: the unknown-site list this walk APPENDS TO (list of UnknownSite)
    @param table_refs: the table-reference list this walk APPENDS TO (list of TableRef)
    @return: nothing; both lists are filled in place
    """
    while on_open != -1:
        # the line comes back on both paths, but THIS caller reads it only when a table was named:
        # an unreadable filter has already been recorded inside _realtime_table_at, against that
        # function's own line
        table, line = _realtime_table_at(blanked, on_open, uid, unknown)
        if table is not None:
            table_refs.append(contract.TableRef(
                table=table, op=REALTIME_OP, uid=uid, line=line, api=API_REALTIME))
        on_args = contract.call_args(blanked, on_open)
        if on_args is None:
            return
        # the balanced close paren's own index: the open paren, plus the argument text, plus one
        on_close = on_open + 1 + len(on_args)
        on_open = _chained_on_open(code_only, on_close + 1)


def _realtime_table_at(blanked, open_idx, uid, unknown):
    """Read the table a realtime subscription filters on, from one `.on(` call.
    Logic: requires the first argument to be the literal 'postgres_changes', then reads
    the `table:` key out of the SECOND argument only, recording an unknown site when
    that key is present with a value it cannot read.

    @param blanked: the source with non-code blanked, string bodies intact (str)
    @param open_idx: the `.on(` call's own open-paren index (int)
    @param uid: the scanned unit's id, for any unknown site (str)
    @param unknown: the unknown-site list this call APPENDS TO (list of UnknownSite)
    @return: (table, line) with table None when this call names none (tuple of str | None, int)
    """
    # THREE SILENCES THAT ARE NOT THE SAME, and the difference is deliberate: a presence or
    # broadcast .on() is no table reference at all, and a filter with NO `table:` key is a
    # whole-schema subscription outside this pack's concern -- both earn no fact and no per-site
    # disclosure. A `table:` key whose value cannot be read IS a genuine miss and becomes an
    # UnknownSite, under the same sentence an unreadable .from() name uses, because the reader's
    # question is identical: which table?
    #
    # The `table:` search is scoped to the second argument because a CALLBACK body may legally hold
    # its own `table:`-shaped object; reading past the filter would mint a table this call never named.
    line = contract.line_of(blanked, open_idx)
    args = contract.call_args(blanked, open_idx)
    if args is None:
        return None, line
    # only the FIRST argument is wanted -- the event name -- so the rest is taken and dropped
    event, _rest = contract.literal_string_arg_and_rest(args)
    if event != POSTGRES_CHANGES:
        return None, line
    parts = contract.split_top_level_args(args)
    if len(parts) < 2:
        return None, line
    filter_text = parts[1]                # parts[1] is the SECOND argument, the filter object -- never the third, the callback
    km = TABLE_KEY_RE.search(filter_text)
    if km is None:
        return None, line
    # the text AFTER the `table:` key, read as a leading literal: a computed value yields None and
    # becomes the UnknownSite below, rather than being pattern-matched into a table name
    table = contract.leading_string_literal(filter_text[km.end():])
    if table is None:
        unknown.append(contract.UnknownSite(uid=uid, line=line, why=reg.SUPABASE_UNKNOWN_TABLE))
    return table, line


def extract(files, model):
    """Return every table, rpc and storage-bucket reference this pack can see.
    Logic: per admitted file, finds the names this file bound to a client, then runs four
    passes -- storage buckets, tables, rpc calls, and realtime subscriptions, the last
    on JS/TS only -- reading an operation off each table call's own chain.

    @param files: an iterable of (uid, source_text) pairs, CONSUMED ONCE -- the production caller
                  passes a generator, so a second pass over it would iterate nothing (iterable)
    @param model: the join spine, read only for `model.units` membership (MapModel)
    @return: one DialectFacts record with table, rpc and bucket references and unknown sites, each
             sorted; no network connection is ever opened to any Supabase project (DialectFacts)
    """
    # THE PASSES DO NOT EACH OWN A LIST: the realtime pass fills the same `table_refs` the .from()
    # pass does, and all four share `unknown`. The sequence of passes does not matter, because
    # every list is sorted on the way out by a key that separates every row this pack can produce --
    # not because the passes own separate lists.
    #
    # What keeps `supabase.storage.from(...)` from being counted twice is the RECEIVER GATE, not the
    # order: that text also matches the table pattern, with `storage` as its receiver, which
    # _is_client rejects.
    #
    # This pack performs NO JOIN -- it emits which names the source referenced and never decides
    # whether this repo defines them.
    # one list per fact kind, each sorted on the way out -- but NOT one list per pass: the realtime
    # pass below fills `table_refs` too, and all four passes share `unknown`
    table_refs, rpc_refs, bucket_refs, unknown = [], [], [], []
    for uid, text in files:                 # one (uid, text) pair per scanned file, in the caller's order
        if not uid.endswith(_EXT):
            continue
        if uid not in model.units:
            continue
        blanked = (contract.blank_py_noncode(text) if uid.endswith(_PY_EXT)
                   else contract.blank_js_noncode(text))
        # contract.blank_js_stringbodies is quote-MECHANICS only and strictly
        # length-preserving, so it is correct over Python-blanked text too
        # (whose triple-quoted bodies are already spaces): one code-only
        # DISCOVERY variant for both languages, no second helper. A
        # `.from('t')` written inside a string's own text can therefore
        # never be matched as a real call site, in either language.
        code_only = contract.blank_js_stringbodies(blanked)
        bound = _bound_names(code_only)

        # ONE NOTE FOR EVERY `name, line = _name_at(...)` IN THE THREE PASSES BELOW: the name is the
        # literal argument when one could be read and None otherwise, and the line comes back either
        # way, because _name_at has already recorded the UnknownSite and the caller only has to skip.
        # The `why` argument is what makes the three calls differ -- which question went unanswered.
        for m in STORAGE_RE.finditer(code_only):
            if not _is_client(m.group(1), bound):
                continue
            name, line = _name_at(blanked, m, uid, reg.SUPABASE_UNKNOWN_BUCKET, unknown)
            if name is not None:
                bucket_refs.append(contract.BucketRef(
                    name=name, uid=uid, line=line, api=API_STORAGE))

        for m in FROM_RE.finditer(code_only):
            if not _is_client(m.group(1), bound):
                continue
            name, line = _name_at(blanked, m, uid, reg.SUPABASE_UNKNOWN_TABLE, unknown)
            if name is None:
                continue
            open_idx = m.end() - 1
            args = contract.call_args(blanked, open_idx)
            op = reg.SUPABASE_OP_UNKNOWN
            if args is not None:
                close = open_idx + 1 + len(args)      # the balanced ')' itself
                vm = VERB_RE.search(_chain_tail(code_only, close + 1))
                if vm is not None:
                    op = _OP_FOR[vm.group(1)]    # the verb maps to "read" or "write"; an unverbed chain keeps the unknown op above
            table_refs.append(contract.TableRef(
                table=name, op=op, uid=uid, line=line, api=API_FROM))

        for m in RPC_RE.finditer(code_only):
            if not _is_client(m.group(1), bound):
                continue
            name, line = _name_at(blanked, m, uid, reg.SUPABASE_UNKNOWN_RPC, unknown)
            if name is not None:
                rpc_refs.append(contract.RpcRef(
                    name=name, uid=uid, line=line, api=API_RPC))

        # Realtime channel table refs -- JS/TS only, see the
        # module comment above CHANNEL_RE for why the Python client is
        # out of scope.
        if uid.endswith(_JS_EXT):
            for m in CHANNEL_RE.finditer(code_only):
                if not _is_client(m.group(1), bound):
                    continue
                open_idx = m.end() - 1
                chan_args = contract.call_args(blanked, open_idx)
                if chan_args is None:
                    continue  # an unterminated .channel(...) names no
                              # table by itself -- nothing to disclose here
                close = open_idx + 1 + len(chan_args)
                on_open = _chained_on_open(code_only, close + 1)
                if on_open == -1:
                    continue
                _walk_on_chain(code_only, blanked, on_open, uid, unknown, table_refs)

            channel_vars = _channel_vars(code_only, bound)
            for m in ON_RE.finditer(code_only):
                if m.group(1) not in channel_vars:
                    continue
                open_idx = m.end() - 1
                _walk_on_chain(code_only, blanked, open_idx, uid, unknown, table_refs)

    return contract.DialectFacts(
        pack=NAME, version=VERSION,
        table_refs=contract.sort_table_refs(table_refs),
        rpc_refs=contract.sort_rpc_refs(rpc_refs),
        bucket_refs=contract.sort_bucket_refs(bucket_refs),
        unknown_sites=contract.sort_unknown(unknown),
        blind=BLIND,
    )


PACK = contract.DialectPack(name=NAME, version=VERSION, detect=detect, extract=extract)
