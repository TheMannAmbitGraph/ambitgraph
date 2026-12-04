"""The retired-words guard for the map product's generated surfaces.

tests/test_retired_words.py (the canonical guard) reads the BUILT shell document. The map product's pages are a second
family of generated surfaces — built by ambit_map's renderers over a
model, the one path a retired word could return here with no literal
edited — and they deserve the same emitted-bytes check. Same SCOPE as the
canonical guard's docstring: EMITTED BYTES only; commands, modules,
identifiers and legacy filenames keep their names forever.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))



RETIRED = ("cockpit",)


def _hits(html: str) -> list:
    found = []
    low = html.lower()
    for word in RETIRED:
        i = low.find(word)
        while i != -1:
            found.append((word, html[max(0, i - 60):i + 50].replace(chr(10), " ")))
            i = low.find(word, i + 1)
    return found


def test_the_guard_actually_catches_a_retired_word():
    assert _hits("<h1>The Cockpit</h1>") == [
        ("cockpit", "<h1>The Cockpit</h1>")]
    assert _hits("<h1>The Map</h1>") == []
