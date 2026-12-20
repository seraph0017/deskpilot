import Cocoa
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let window = NSWindow(contentRect: NSRect(x: 60,y: 90,width: 480,height: 170), styleMask: [.titled,.closable], backing: .buffered, defer: false)
window.title = "DeskPilot Fixture"
let field = NSTextField(frame: NSRect(x: 24,y: 102,width: 430,height: 30))
field.setAccessibilityIdentifier("editor")
let button = NSButton(title: "检查", target: nil, action: nil)
button.frame = NSRect(x: 24,y: 34,width: 120,height: 36)
button.setAccessibilityIdentifier("verify")
class Target: NSObject {
    @objc func verify(_ sender:NSButton) {
        sender.title = field.stringValue == "你好，DeskPilot" ? "已验证" : "未通过"
    }
}
let target = Target()
button.target = target
button.action = #selector(Target.verify(_:))
window.contentView!.addSubview(field)
window.contentView!.addSubview(button)
window.orderFrontRegardless()
app.run()
