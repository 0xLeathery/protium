#!/usr/bin/env python3
"""Build Proton's Japanese font collection from the checked-in Ume fonts and name patches.

Run with python3 -I -B macos/make-fonts.py <output.ttc>. The build uses a pinned,
pure Python FontTools wheel. Set FONTTOOLS_WHEEL to a local copy for offline builds.
Nothing is installed into the system Python or the shipped runtime.
"""
# SPDX-License-Identifier: GPL-3.0-or-later
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

FONTS = Path(__file__).resolve().parents[1] / "fonts"
WHEEL_URL = ("https://files.pythonhosted.org/packages/79/6c/"
             "10280af05b44fafd1dff69422805061fa1af29270bc52dce031ac69540bf/fonttools-4.60.2-py3-none-any.whl")
WHEEL_SHA256 = "73cf92eeda67cf6ff10c8af56fc8f4f07c1647d989a979be9e388a49be26552a"

# Same face order and patches as the msgothic.ttc target in Makefile.in.
FACES = (
    ("ume-tgo4.ttf", "UmeGothic", "MS Gothic", "ＭＳ ゴシック"),
    ("ume-pgo4.ttf", "UmePGothic", "MS PGothic", "ＭＳ Ｐゴシック"),
    ("ume-ugo4.ttf", "UmeUIGothic", "MS UI Gothic", "MS UI Gothic"),
)


def build(work, dest):
    wheel = work / "fonttools.whl"
    if os.environ.get("FONTTOOLS_WHEEL"):
        wheel.write_bytes(Path(os.environ["FONTTOOLS_WHEEL"]).read_bytes())
    else:
        subprocess.run(["curl", "-fsSL", "--proto", "=https", "--retry", "3", "-o", wheel, WHEEL_URL], check=True)
    if hashlib.sha256(wheel.read_bytes()).hexdigest() != WHEEL_SHA256:
        sys.exit("FontTools wheel checksum mismatch")
    sys.path.insert(0, str(wheel))
    from fontTools.ttLib import TTCollection, TTFont

    collection = TTCollection()
    for filename, patch, _, _ in FACES:
        font = TTFont(FONTS / "ume" / filename, recalcTimestamp=False)
        xml = work / (patch + ".ttx")
        font.saveXML(xml, tables=["name"])
        subprocess.run(["patch", "-s", "-F", "0", xml, FONTS / "patches" / (patch + "-nametable.patch")], check=True)
        font.importXML(xml)
        # Ume tags Mac Roman text with the Windows Japanese language ID. Some
        # readers then decode "MS PGothic" as UTF-16. Use Mac English for those
        # records and leave both Windows locales intact.
        for name in font["name"].names:
            if (name.platformID, name.platEncID, name.langID) == (1, 0, 0x411):
                name.langID = 0
        collection.fonts.append(font)

    # Check the serialized faces, including advances and glyphs that determine Japanese layout.
    path = work / "msgothic.ttc"
    collection.save(path)
    with TTCollection(path) as result:
        if len(result.fonts) != len(FACES):
            sys.exit("Incomplete msgothic.ttc")
        for face, (filename, _, english, japanese) in zip(result.fonts, FACES):
            for lang, expected in ((0x409, english), (0x411, japanese)):
                for name_id in (1, 4):
                    name = face["name"].getName(name_id, 3, 1, lang)
                    if not name or name.toUnicode() != expected:
                        sys.exit(f"Missing font name {expected} in {filename}")
            with TTFont(FONTS / "ume" / filename) as source:
                for tag in ("cmap", "glyf", "hmtx"):
                    if face.getTableData(tag) != source.getTableData(tag):
                        sys.exit(f"Changed {tag} in {filename}")
    dest.write_bytes(path.read_bytes())


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: make-fonts.py <output.ttc>")
    with tempfile.TemporaryDirectory() as tmp:
        build(Path(tmp), Path(sys.argv[1]))
