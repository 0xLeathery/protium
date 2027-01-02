// Read the packaged collection directly. Don't register fonts on the runner.
// SPDX-License-Identifier: GPL-3.0-or-later
import CoreText
import Foundation

let file = URL(fileURLWithPath: CommandLine.arguments[1])
guard let descriptors = CTFontManagerCreateFontDescriptorsFromURL(file as CFURL) as? [CTFontDescriptor],
      descriptors.count == 3 else { fatalError("Expected three faces in msgothic.ttc") }

let sample = Array("日あiW魔法使いの夜設定アイウ".utf16)
var kanaWidths = Set<CGFloat>()
var families = Set<String>()
for descriptor in descriptors {
    let font = CTFontCreateWithFontDescriptor(descriptor, 4096, nil)
    let name = CTFontCopyFamilyName(font) as String
    families.insert(name)
    var glyphs = [CGGlyph](repeating: 0, count: sample.count)
    guard CTFontGetGlyphsForCharacters(font, sample, &glyphs, sample.count),
          !glyphs.contains(0) else { fatalError("Missing Japanese glyphs in \(name)") }
    var widths = [CGSize](repeating: .zero, count: sample.count)
    CTFontGetAdvancesForGlyphs(font, .horizontal, glyphs, &widths, glyphs.count)
    kanaWidths.insert(widths[1].width)
    if name == "MS Gothic" {
        precondition(widths[0].width == widths[1].width && widths[2].width == widths[3].width)
    } else {
        precondition(widths[1].width < widths[0].width && widths[2].width < widths[3].width)
    }
    print("\(name) passed glyph and spacing checks")
}
precondition(families == ["MS Gothic", "MS PGothic", "MS UI Gothic"] && kanaWidths.count == 3)

// Read the remaining packaged families from the same app, without using system fallback.
for (filename, expected, text) in [
    ("simsun.ttc", ["SimSun", "NSimSun"], "简体中文游戏设置"),
    ("msyh.ttf", ["Microsoft YaHei"], "简体中文游戏设置"),
    ("malgun.ttf", ["Malgun Gothic"], "한국어게임설정"),
    ("nirmala.ttf", ["Nirmala UI"], "हिन्दी বাংলা தமிழ் తెలుగు")
] {
    let url = file.deletingLastPathComponent().appendingPathComponent(filename)
    guard let faces = CTFontManagerCreateFontDescriptorsFromURL(url as CFURL) as? [CTFontDescriptor],
          faces.count == expected.count else { fatalError("Missing faces in \(filename)") }
    var found = Set<String>()
    for face in faces {
        let font = CTFontCreateWithFontDescriptor(face, 16, nil)
        found.insert(CTFontCopyFamilyName(font) as String)
        let characters = Array(text.utf16)
        var glyphs = [CGGlyph](repeating: 0, count: characters.count)
        precondition(CTFontGetGlyphsForCharacters(font, characters, &glyphs, characters.count))
        precondition(!glyphs.contains(0))
    }
    precondition(found == Set(expected))
}
