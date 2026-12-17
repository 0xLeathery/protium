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
