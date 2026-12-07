// Draws Protium's menu bar template: the app icon's plate with the P and proton cut out.
//
//   swift make-menubar-icon.swift <size in pixels> <output.png>

import AppKit

let args = CommandLine.arguments
guard args.count == 3, let size = Int(args[1]), size >= 16 else {
    FileHandle.standardError.write("usage: make-menubar-icon.swift <size> <output.png>\n".data(using: .utf8)!)
    exit(64)
}

let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: size, pixelsHigh: size, bitsPerSample: 8,
                           samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                           colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
let ctx = NSGraphicsContext.current!.cgContext
let scale = CGFloat(size) / 1024
ctx.scaleBy(x: scale, y: scale)

let plate = CGRect(x: 100, y: 100, width: 824, height: 824)
ctx.addPath(CGPath(roundedRect: plate, cornerWidth: 186, cornerHeight: 186, transform: nil))
ctx.setFillColor(gray: 1, alpha: 1)
ctx.fillPath()

// AppKit tints the template using its alpha channel; the P and proton stay transparent.
ctx.setBlendMode(.destinationOut)
let weight: CGFloat = 96
let stem = CGRect(x: 356 - weight / 2, y: 254, width: weight, height: 500)
ctx.addPath(CGPath(roundedRect: stem, cornerWidth: weight / 2, cornerHeight: weight / 2, transform: nil))
ctx.fillPath()
let bowl = CGPoint(x: 556, y: 578)
ctx.setStrokeColor(gray: 1, alpha: 1)
ctx.setLineWidth(weight)
ctx.strokeEllipse(in: CGRect(x: bowl.x - 176, y: bowl.y - 176, width: 352, height: 352))
ctx.fillEllipse(in: CGRect(x: bowl.x - 70, y: bowl.y - 70, width: 140, height: 140))

NSGraphicsContext.current = nil
try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: args[2]))
