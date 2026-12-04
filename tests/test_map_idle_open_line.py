"""The line a map prints at startup must agree with what its span means.

`--idle-minutes 0` means NEVER, and the map's own help text says so. THE STATUS
LINE selects its sentence on that fact: "a span of zero OR LESS means the map
never ends itself, so the line that offers a countdown is the wrong one for
both". THE STARTUP LINE must select on the same fact -- its countdown sentence
interpolates the span into "it stops on its own {minutes} minutes after the
last page is closed".

A startup line that took the countdown sentence at zero would tell a reader who
asks for a map that never expires, in the first line the product prints to
them, that it expires immediately. One fact, two readers: these pins put both
under a single decider so they cannot drift apart.
"""
from ambit_map import daemon, registry as reg


def test_the_countdown_template_really_does_promise_zero_minutes():
    """Characterisation of WHY a selection is needed at all.

    The countdown sentence is a template with the span interpolated, so at
    zero it reads "stops on its own 0 minutes after the last page is
    closed". This states that plainly, and it stays true while the
    selection holds, because the template is not wrong -- it is simply the
    wrong sentence for a span that never ends.
    """
    line = reg.DAEMON_OPEN.format(url="http://127.0.0.1:1/", repo="repo",
                                  cmd="ambit map", minutes=0,
                                  minute_word=reg.count_word(0, "minute", "minutes"), out="")
    assert "0 minutes" in line, (
        "the countdown template no longer interpolates the span; this pin's "
        "premise is gone and the selection it justifies needs rechecking")


def test_one_decider_says_which_spans_end_by_themselves():
    """Both lines that speak about the span read ONE predicate.

    Two lines that each decide "0 or less = never" on their own can
    disagree, one taught the rule and the other not. A shared decider is
    the only form in which they cannot diverge, so the pin is on the
    predicate rather than on two sentences happening to agree.
    """
    for span in (0, -1, -30, None):
        assert daemon.ends_by_itself(span) is False, (
            "%r should mean the map never ends itself" % (span,))
    for span in (1, 30, 1440):
        assert daemon.ends_by_itself(span) is True, (
            "%r is a real countdown" % (span,))


def _startup(minutes):
    """The startup line as a caller would actually see it for that span."""
    return daemon.open_line(url="http://127.0.0.1:1/", repo="repo",
                            cmd="ambit map", minutes=minutes, out="")


def test_a_span_of_zero_does_not_promise_a_countdown():
    """0 means never, so the startup line must not offer a number of
    minutes after which the map stops."""
    line = _startup(0)
    assert "0 minutes" not in line, (
        "the startup line promised a 0-minute countdown: %r" % line)
    assert "never" in line.lower(), (
        "the startup line does not say the map will not stop itself: %r" % line)


def test_a_negative_span_does_not_promise_a_countdown_either():
    """The help text says "0 or less = never" and the status line treats
    both alike; a negative span must not reach a reader as a
    countdown of negative minutes."""
    line = _startup(-5)
    assert "-5" not in line, (
        "the startup line printed a negative countdown: %r" % line)
    assert "never" in line.lower()


def test_an_ordinary_span_still_states_its_countdown_and_how_to_stop():
    """The control that makes the two pins above measurements: a real span
    still gets the countdown sentence, with its own number and the stop
    command, so "no countdown" at zero means the rule fired rather than
    that the line lost its countdown for everybody."""
    line = _startup(daemon.PRODUCT_IDLE_MINUTES)
    assert "stops on its own" in line
    assert str(daemon.PRODUCT_IDLE_MINUTES) in line, (
        "the line no longer says how long")
    assert "--stop" in line, "the line no longer says how to stop it now"


def test_the_never_line_still_says_how_to_stop_it():
    """A map that never ends itself is the one a reader MOST needs the stop
    command for, so the never sentence must carry it too -- losing it there
    would trade a false promise for an unstoppable map."""
    line = _startup(0)
    assert "--stop" in line, (
        "the never line does not say how to stop the map: %r" % line)
