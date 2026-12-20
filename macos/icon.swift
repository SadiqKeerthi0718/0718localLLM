import Cocoa
let home = URL(fileURLWithPath:"build/Atlas.iconset")
try FileManager.default.createDirectory(at:home,withIntermediateDirectories:true)
for size in [16,32,128,256,512] {
    for scale in [1,2] {
        let n=size*scale
        let bitmap=NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:n,pixelsHigh:n,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current=NSGraphicsContext(bitmapImageRep:bitmap)
        let factor=CGFloat(n)/1024
        NSGraphicsContext.current!.cgContext.scaleBy(x:factor,y:factor)
        let back=NSBezierPath(roundedRect:NSRect(x:85,y:85,width:854,height:854),xRadius:197,yRadius:197)
        NSGradient(starting:NSColor(red:0.03,green:0.08,blue:0.22,alpha:1),ending:NSColor(red:0.14,green:0.34,blue:0.81,alpha:1))!.draw(in:back,angle:65)
        let mark=NSBezierPath()
        mark.move(to:NSPoint(x:257,y:270));mark.line(to:NSPoint(x:510,y:764));mark.line(to:NSPoint(x:766,y:270))
        mark.lineWidth=84;mark.lineCapStyle = .round;mark.lineJoinStyle = .round
        NSColor.white.setStroke();mark.stroke()
        NSColor(red:0.29,green:0.94,blue:0.95,alpha:1).setFill()
        NSBezierPath(ovalIn:NSRect(x:441,y:286,width:142,height:142)).fill()
        NSGraphicsContext.restoreGraphicsState()
        let name="icon_\(size)x\(size)"+(scale==2 ? "@2x":"")+".png"
        try bitmap.representation(using:.png,properties:[:])!.write(to:home.appendingPathComponent(name))
    }
}
