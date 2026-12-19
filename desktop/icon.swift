// Render the LookThrough monogram at Retina resolution during packaging.
import AppKit
let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: 1024, pixelsHigh: 1024,
    bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
    colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: bitmap)
let tile = NSBezierPath(roundedRect: NSRect(x: 96, y: 96, width: 832, height: 832),
                        xRadius: 186, yRadius: 186)
let green = NSColor(srgbRed: 0.10, green: 0.36, blue: 0.27, alpha: 1)
NSGradient(starting: green.blended(withFraction: 0.26, of: .black)!,
           ending: green.blended(withFraction: 0.13, of: .white)!)!.draw(in: tile, angle: 78)
let font = NSFont(name: "Georgia-Bold", size: 390) ?? NSFont.boldSystemFont(ofSize: 390)
let label = NSAttributedString(string: "LT", attributes: [.font: font, .foregroundColor: NSColor.white])
label.draw(at: NSPoint(x: (1024 - label.size().width)/2, y: 512 - font.capHeight/2 + font.descender))
try bitmap.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: "build/icon.png"))
