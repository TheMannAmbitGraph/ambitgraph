"""The time bound the backtracking tests hold a reader to, and the one way they time a read.

Each of those tests feeds a reader an invented file holding one long stretch of whitespace in the place where a regular
expression with overlapping repeats would retry that stretch many ways. A linear read of such a file takes milliseconds
and a backtracking one takes tens of seconds, so a bound of two seconds sits more than tenfold from both.
"""
import time

READ_BOUND_SECONDS = 2.0


def timed(label, read):
    """Run one read, measure how long it took, and print the measurement so a run's output records it.

    @param label: a name for the read, printed beside its seconds (str)
    @param read: the read to run, called with no arguments (callable)
    @return: what the read returned and its wall-clock seconds (tuple of object, float)
    """
    began = time.perf_counter()
    result = read()
    seconds = time.perf_counter() - began
    print(f"LINEAR-READ {label} {seconds:.4f} s", flush=True)
    return result, seconds
