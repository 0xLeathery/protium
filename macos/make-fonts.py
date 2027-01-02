#!/usr/bin/env python3
"""Build Japanese, Simplified Chinese, Korean and Indic fonts from Proton's sources.

Run with python3 -I -B macos/make-fonts.py <font-directory>. Set FONTTOOLS_WHEEL and AFDKO_WHEEL
to local copies of the pinned wheels for offline builds.
Nothing is installed into the system Python or the shipped runtime.
"""
# SPDX-License-Identifier: GPL-3.0-or-later
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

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


# AFDKO supplies makeotfexe and its Python outline converter. No installation needed.
AFDKO = {
    "darwin": ("8e/a4/c9fb6d34f0db1cbbf16e61d0a87c056d1bf757dafbbcfc1679329f5d658b/"
               "afdko-3.9.7-py3-none-macosx_10_9_universal2.whl",
               "41d8064ee126384b151cdcbc016e50c4d6a9874584a68dca22278117672f3ee3"),
    "linux": ("c5/50/f0d494b0ecaa4e3527dae850ad442f3c122806751a23ae9b988018281c2c/"
              "afdko-3.9.7-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl",
              "cc4e2c847d48b8120a2a7b9c1a16d7171677439c1430fa7473d1d723a40b5392"),
}


def load_wheel(work, key, url, digest):
    wheel = work / (key + ".whl")
    if os.environ.get(key):
        wheel.write_bytes(Path(os.environ[key]).read_bytes())
    else:
        subprocess.run(["curl", "-fsSL", "--proto", "=https", "--retry", "3", "-o", wheel, url], check=True)
    if hashlib.sha256(wheel.read_bytes()).hexdigest() != digest:
        sys.exit(f"{key} checksum mismatch")
    sys.path.insert(0, str(wheel))
    return wheel


def build_source_han(work):
    from fontTools.ttLib import TTCollection, TTFont

    url, digest = AFDKO[sys.platform]
    wheel = load_wheel(work, "AFDKO_WHEEL", "https://files.pythonhosted.org/packages/" + url, digest)
    compiler = work / "makeotfexe"
    with zipfile.ZipFile(wheel) as archive:
        compiler.write_bytes(archive.read("afdko-3.9.7.data/scripts/makeotfexe"))
    compiler.chmod(0o700)
    from afdko.otf2ttf import otf_to_ttf

    # Follow Makefile.in. All three Chinese aliases share the same outlines.
    source = FONTS / "source-han-sans"
    for region, suffix, aliases in (("CN", "SC", ("SimSun", "NSimSun", "YaHei")),
                                    ("KR", "K", ("Malgun",))):
        collection = TTCollection()
        for alias in aliases:
            path = work / (alias + ".otf")
            subprocess.run([compiler, "-f", source / ("cidfont.ps.OTC." + suffix), "-omitMacNames",
                            "-ff", source / ("features.OTC." + suffix), "-lic", "ADOBE",
                            "-mf", FONTS / "patches" / (alias + "-FontMenuNameDB"), "-r", "-nS", "-cs", "25",
                            "-ch", source / f"UniSourceHanSans{region}-UTF32-H",
                            "-ci", source / f"SourceHanSans_{region}_sequences.txt", "-o", path],
                           cwd=work, check=True)
            with TTFont(path, recalcTimestamp=False) as face:
                names = face["name"]
                # Avoid duplicate PostScript identities when registering the aliases together.
                names.setName("Protium" + alias, 6, 3, 1, 0x409)
                names.setName("Protium" + alias + "-" + names.getDebugName(5), 3, 3, 1, 0x409)
                if alias == aliases[0]:
                    otf_to_ttf(face, post_format=3.0)
                    face.save(path.with_suffix(".ttf"))
                font = TTFont(work / (aliases[0] + ".ttf"), recalcTimestamp=False)
                font["name"] = names
                if alias in ("SimSun", "NSimSun"):
                    collection.fonts.append(font)
                else:
                    font.save(work / ("msyh.ttf" if region == "CN" else "malgun.ttf"))
                    font.close()
        if collection.fonts:
            collection.save(work / "simsun.ttc")
            collection.close()


def build_nirmala(work, wheel):
    # Match the Nirmala UI recipe in Makefile.in, including its script coverage and ranges.
    families = (
        "Sans", "SansChakma", "SansBengaliUI", "SansDevanagariUI", "SansGujaratiUI",
        "SansGurmukhiUI", "SansKannadaUI", "SansMalayalamUI", "SansMeeteiMayek", "SansOlChiki",
        "SansOriyaUI", "SansSinhalaUI", "SansSoraSompeng", "SansTamilUI", "SansTeluguUI",
        "SerifTibetan", "SansMath", "SansSymbols2",
    )
    inputs = [FONTS / "noto" / f"Noto{family}-Regular.ttf" for family in families]
    # The existing merger is a CLI. Give it the same verified wheel and private temp directory.
    subprocess.run([sys.executable, "-B", "-S", FONTS / "scripts/merge.py", *inputs, "NirmalaUI",
                    "Nirmala UI", "Regular", FONTS / "ranges/nirmala", work / "nirmala.ttf"],
                   env={**os.environ, "PYTHONPATH": str(wheel), "TMPDIR": str(work)}, check=True)


def build(work, dest):
    wheel = load_wheel(work, "FONTTOOLS_WHEEL", WHEEL_URL, WHEEL_SHA256)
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
    build_nirmala(work, wheel)
    build_source_han(work)
    for filename, families, sample in (
        ("simsun.ttc", ["SimSun", "NSimSun"], "简体中文设置"),
        ("msyh.ttf", ["Microsoft YaHei"], "简体中文设置"),
        ("malgun.ttf", ["Malgun Gothic"], "한국어설정"),
        ("nirmala.ttf", ["Nirmala UI"], "हिन्दी বাংলা தமிழ் తెలుగు"),
    ):
        for index, family in enumerate(families):
            with TTFont(work / filename, fontNumber=index) as face:
                cmap = face.getBestCmap()
                if face["name"].getDebugName(1) != family or any(
                        not face.getGlyphID(cmap[ord(c)]) for c in sample):
                    sys.exit(f"Missing family or glyphs in {family}")
    dest.mkdir(parents=True, exist_ok=True)
    for filename in ("msgothic.ttc", "simsun.ttc", "msyh.ttf", "malgun.ttf", "nirmala.ttf"):
        (dest / filename).write_bytes((work / filename).read_bytes())


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: make-fonts.py <font-directory>")
    with tempfile.TemporaryDirectory() as tmp:
        build(Path(tmp), Path(sys.argv[1]))
