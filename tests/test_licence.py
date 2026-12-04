"""The project is licensed under the Apache License 2.0, in the source tree and in the built wheel.

The licence text is pinned by its sha256: the file published at
https://www.apache.org/licenses/LICENSE-2.0.txt, byte for byte. The wheel is built once per
session by tests/_wheel_build.py, or named by AMBIT_CAKE_WHEEL for a release artifact.
"""
import hashlib
import zipfile
from pathlib import Path

import pytest

from _wheel_build import product_wheel  # tests/_wheel_build.py

REPO = Path(__file__).resolve().parents[1]
# sha256 of https://www.apache.org/licenses/LICENSE-2.0.txt (11358 bytes, LF line endings)
APACHE_2_SHA256 = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"


@pytest.fixture(scope="module")
def wheel(tmp_path_factory):
    return product_wheel(tmp_path_factory)


def wheel_metadata(wheel_path):
    """Read the METADATA file of a wheel as its header lines.

    @param wheel_path: the built wheel (Path)
    @return: the metadata header lines, stopping at the blank line before the description (list of str)
    """
    with zipfile.ZipFile(wheel_path) as archive:
        # the one METADATA entry, inside the wheel's <name>-<version>.dist-info folder
        name = next(entry for entry in archive.namelist() if entry.endswith(".dist-info/METADATA"))
        text = archive.read(name).decode("utf-8")
    # the headers end at the first blank line; the long description follows it
    return text.split("\n\n", 1)[0].splitlines()


def test_the_licence_file_is_the_apache_2_text_verbatim():
    assert hashlib.sha256((REPO / "LICENSE").read_bytes()).hexdigest() == APACHE_2_SHA256


def test_the_wheel_metadata_declares_apache_2_as_its_licence_expression(wheel):
    headers = wheel_metadata(wheel)
    assert "License-Expression: Apache-2.0" in headers
    # neither the older free-text licence field nor a licence classifier sits beside the expression
    assert not any(line.startswith("License:") for line in headers)
    assert not any(line.startswith("Classifier: License ::") for line in headers)


def test_the_wheel_carries_the_apache_2_text_as_its_licence_file(wheel):
    with zipfile.ZipFile(wheel) as archive:
        # PEP 639 places licence files under <name>.dist-info/licenses/
        licences = [entry for entry in archive.namelist() if entry.endswith(".dist-info/licenses/LICENSE")]
        assert len(licences) == 1
        assert hashlib.sha256(archive.read(licences[0])).hexdigest() == APACHE_2_SHA256
