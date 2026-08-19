import AppKit
import CoreGraphics

/// 抽象的 "Token" 图标。
///
/// 设计语言：立体派/未来主义字体拼贴——把 T·O·K·E·N 五个字母拆成几何板条（slab），
/// 每个字母绕自身中心旋转、错位、互相叠压，构成一个非从左到右的抽象字标；
/// 其中 "O" 用圆环（token 币）表现，"K" 用斜杠分叉，"N" 用两根立柱加斜杠，
/// 右下角一枚小币环与一条横向"切割光线"点缀。菜单栏用黑色模板剪影，App 图标用彩色版。
public enum TokenIcon {

    // MARK: - 公共入口

    /// 菜单栏图标（模板图：黑色剪影，系统自动适配深浅色）。
    public static func menuBarImage(size: CGFloat = 18) -> NSImage {
        let image = NSImage(size: NSSize(width: size, height: size), flipped: false) { rect in
            guard let ctx = NSGraphicsContext.current?.cgContext else { return false }
            drawMark(in: ctx, rect: rect, style: .template, ink: .black)
            return true
        }
        image.isTemplate = true
        return image
    }

    /// App 图标（圆角渐变底 + 彩色字标）。
    public static func appIcon(size: CGFloat) -> NSImage {
        NSImage(size: NSSize(width: size, height: size), flipped: false) { rect in
            guard let ctx = NSGraphicsContext.current?.cgContext else { return false }
            drawAppIcon(in: ctx, rect: rect)
            return true
        }
    }

    // MARK: - 渲染导出（供 build.sh 生成 AppIcon.icns 与设计预览）

    public static func renderIconset(to dir: String) throws {
        let fm = FileManager.default
        try fm.createDirectory(atPath: dir, withIntermediateDirectories: true)

        let sizes: [(name: String, px: Int)] = [
            ("icon_16x16.png", 16), ("icon_16x16@2x.png", 32),
            ("icon_32x32.png", 32), ("icon_32x32@2x.png", 64),
            ("icon_128x128.png", 128), ("icon_128x128@2x.png", 256),
            ("icon_256x256.png", 256), ("icon_256x256@2x.png", 512),
            ("icon_512x512.png", 512), ("icon_512x512@2x.png", 1024),
        ]
        for item in sizes {
            let img = appIcon(size: CGFloat(item.px))
            try writePNG(img, to: URL(fileURLWithPath: dir).appendingPathComponent(item.name))
        }
        // 设计预览：菜单栏 18pt / 36pt 剪影
        try writePNG(menuBarImage(size: 18), to: URL(fileURLWithPath: dir).appendingPathComponent("menu_preview_18.png"))
        try writePNG(menuBarImage(size: 36), to: URL(fileURLWithPath: dir).appendingPathComponent("menu_preview_36.png"))
    }

    private static func writePNG(_ image: NSImage, to url: URL) throws {
        guard let tiff = image.tiffRepresentation,
              let rep = NSBitmapImageRep(data: tiff),
              let png = rep.representation(using: .png, properties: [:]) else {
            throw NSError(domain: "TokenIcon", code: 1, userInfo: [NSLocalizedDescriptionKey: "PNG 编码失败"])
        }
        try png.write(to: url)
    }

    // MARK: - 绘制

    private enum Style { case template, color }

    private static func drawAppIcon(in ctx: CGContext, rect: CGRect) {
        // 圆角背景
        let corner = rect.width * 0.2237
        let bg = CGPath(roundedRect: rect, cornerWidth: corner, cornerHeight: corner, transform: nil)
        ctx.addPath(bg)
        ctx.clip()

        // 深靛蓝对角渐变
        let colors = [
            NSColor(srgbRed: 0.36, green: 0.31, blue: 0.68, alpha: 1).cgColor,
            NSColor(srgbRed: 0.15, green: 0.12, blue: 0.33, alpha: 1).cgColor,
        ]
        if let grad = CGGradient(colorsSpace: CGColorSpaceCreateDeviceRGB(),
                                 colors: colors as CFArray, locations: [0, 1]) {
            ctx.drawLinearGradient(grad,
                                   start: CGPoint(x: rect.minX, y: rect.maxY),
                                   end: CGPoint(x: rect.maxX, y: rect.minY),
                                   options: [])
        }

        // 字标：暖纸色字母 + 琥珀色币环
        let ink = NSColor(srgbRed: 0.96, green: 0.94, blue: 0.89, alpha: 1).cgColor
        let coin = NSColor(srgbRed: 1.0, green: 0.78, blue: 0.35, alpha: 1).cgColor
        let markRect = rect.insetBy(dx: rect.width * 0.13, dy: rect.height * 0.13)
        drawMark(in: ctx, rect: markRect, style: .color, ink: ink, coin: coin)
    }

    /// 核心字标：单位坐标 0...1（y 向上），由 slab（板条）与 ring（圆环）组成。
    ///
    /// 构图（立体派拼贴）：
    /// - 中央大圆环 O（token 币）为视觉锚点；
    /// - 左上 N（双立柱 + 斜杠）、右上 T（顶杠 + 立柱，压过圆环顶部）、
    ///   右下 K（立柱 + 上下分叉斜杠）、右侧 E（立柱 + 三横杠）围绕圆环错位排布；
    /// - 一条横向"切割光线"穿过圆环，右下角一枚小币环点缀。
    /// 各字母角度不同、互相叠压，形成非从左到右的抽象字标。
    private static func drawMark(in ctx: CGContext, rect: CGRect,
                                 style: Style, ink: CGColor, coin: CGColor? = nil) {
        ctx.saveGState()
        ctx.translateBy(x: rect.minX, y: rect.minY)
        ctx.scaleBy(x: rect.width, y: rect.height)

        // 整体轻微倾斜 + 向内收缩留边
        ctx.translateBy(x: 0.5, y: 0.5)
        ctx.rotate(by: -7 * .pi / 180)
        ctx.scaleBy(x: 0.96, y: 0.96)
        ctx.translateBy(x: -0.5, y: -0.5)

        // 模板版所有形状不透明（剪影合一）；彩色版保留叠压透明度
        let shapeAlpha: (CGFloat) -> CGFloat = { style == .template ? 1.0 : $0 }
        let coinColor = (style == .template) ? ink : (coin ?? ink)

        // ---- O：中央圆环（锚点）----
        ring(ctx, cx: 0.46, cy: 0.50, rOut: 0.185, rIn: 0.118, rotation: 0,
             alpha: shapeAlpha(1.0), color: ink)

        // ---- N：左下（双立柱 + 斜杠）----
        slab(ctx, 0.13, 0.30, 0.085, 0.34, rotation: -4, alpha: shapeAlpha(0.95), color: ink)
        slab(ctx, 0.30, 0.30, 0.085, 0.34, rotation: -4, alpha: shapeAlpha(0.95), color: ink)
        slab(ctx, 0.215, 0.47, 0.19, 0.070, rotation: -40, alpha: shapeAlpha(0.92), color: ink)

        // ---- T：左上（顶杠 + 立柱，压过圆环顶部）----
        slab(ctx, 0.36, 0.76, 0.29, 0.125, rotation: -8, alpha: shapeAlpha(1.0), color: ink)
        slab(ctx, 0.475, 0.50, 0.092, 0.30, rotation: -8, alpha: shapeAlpha(1.0), color: ink)

        // ---- K：右下（立柱 + 上下分叉斜杠）----
        slab(ctx, 0.62, 0.26, 0.088, 0.40, rotation: 6, alpha: shapeAlpha(0.92), color: ink)
        slab(ctx, 0.655, 0.575, 0.195, 0.068, rotation: -38, alpha: shapeAlpha(0.9), color: ink)
        slab(ctx, 0.655, 0.315, 0.195, 0.068, rotation: 38, alpha: shapeAlpha(0.9), color: ink)

        // ---- E：右侧（立柱 + 三横杠，整体左倾）----
        slab(ctx, 0.775, 0.455, 0.078, 0.24, rotation: -16, alpha: shapeAlpha(0.88), color: ink)
        slab(ctx, 0.775, 0.455, 0.16, 0.064, rotation: -16, alpha: shapeAlpha(0.86), color: ink)
        slab(ctx, 0.775, 0.575, 0.16, 0.064, rotation: -16, alpha: shapeAlpha(0.86), color: ink)
        slab(ctx, 0.775, 0.695, 0.16, 0.064, rotation: -16, alpha: shapeAlpha(0.86), color: ink)

        // ---- 横向"切割光线"（抽象点缀，穿过圆环）----
        slab(ctx, 0.05, 0.52, 0.90, 0.030, rotation: -6, alpha: shapeAlpha(0.30), color: ink)

        // ---- 右下小币环（点缀）----
        ring(ctx, cx: 0.875, cy: 0.17, rOut: 0.070, rIn: 0.038, rotation: 0,
             alpha: shapeAlpha(1.0), color: coinColor)

        ctx.restoreGState()
    }

    /// 单位坐标板条（矩形，可旋转）。
    private static func slab(_ ctx: CGContext, _ x: CGFloat, _ y: CGFloat,
                             _ w: CGFloat, _ h: CGFloat,
                             rotation: CGFloat, alpha: CGFloat, color: CGColor = .black) {
        ctx.saveGState()
        ctx.translateBy(x: x + w / 2, y: y + h / 2)
        ctx.rotate(by: rotation * .pi / 180)
        ctx.setFillColor(color)
        ctx.setAlpha(alpha)
        ctx.fill(CGRect(x: -w / 2, y: -h / 2, width: w, height: h))
        ctx.restoreGState()
    }

    /// 单位坐标圆环（奇偶填充打孔）。
    private static func ring(_ ctx: CGContext, cx: CGFloat, cy: CGFloat,
                             rOut: CGFloat, rIn: CGFloat,
                             rotation: CGFloat, alpha: CGFloat, color: CGColor = .black) {
        ctx.saveGState()
        ctx.translateBy(x: cx, y: cy)
        ctx.rotate(by: rotation * .pi / 180)
        ctx.setFillColor(color)
        ctx.setAlpha(alpha)
        let path = CGMutablePath()
        path.addEllipse(in: CGRect(x: -rOut, y: -rOut, width: rOut * 2, height: rOut * 2))
        path.addEllipse(in: CGRect(x: -rIn, y: -rIn, width: rIn * 2, height: rIn * 2))
        ctx.addPath(path)
        ctx.fillPath(using: .evenOdd)
        ctx.restoreGState()
    }
}
