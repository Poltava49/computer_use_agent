// Copyright 2026 Computer Use Agent contributors
import Foundation
import JavaScriptCore

// Run the fixture's own listener code on a minimal in-memory DOM.
let context = JSContext()!
context.exceptionHandler = { _, _ in fatalError("Fixture script failed") }
let page = try String(contentsOfFile: CommandLine.arguments[1], encoding: .utf8)
let chunks = page.components(separatedBy: "<script>")
precondition(chunks.count == 2)
let script = chunks[1].components(separatedBy: "</script>")
precondition(script.count == 2)
let ids = page.components(separatedBy: "aria-controls=\"").dropFirst().map { String($0.prefix(2)) }
precondition(ids == (CommandLine.arguments[2] == "reverse" ? ["p2", "p1"] : ["p1", "p2"]))
for id in ids {
    precondition(page.contains("<p id=\"\(id)\" hidden>"))
    precondition(page.contains("<button type=\"button\" aria-expanded=\"false\" aria-controls=\"\(id)\">"))
}
context.setObject(ids, forKeyedSubscript: "ids" as NSString)
context.evaluateScript("""
const panels = { p1: { hidden: true }, p2: { hidden: true } };
const buttons = ids.map(id => ({
    "aria-controls": id,
    "aria-expanded": "false",
    getAttribute(key) { return this[key]; },
    setAttribute(key, value) { this[key] = value; },
    addEventListener(event, callback) { this[event] = callback; }
}));
const document = {
    querySelectorAll(selector) { if (selector === "button") return buttons; },
    getElementById(id) { return panels[id]; }
};
""")
context.evaluateScript(script[0])
let result = context.evaluateScript("""
function verify(a, b) {
    for (let i = 0; i < 2; i++) {
        const expected = [a, b][i];
        if (buttons[i]["aria-expanded"] !== String(expected) ||
            panels[ids[i]].hidden !== !expected) throw Error();
    }
}
verify(false, false);
buttons[0].click(); verify(true, false);
buttons[0].click(); verify(false, false);
buttons[1].click(); verify(false, true);
buttons[1].click(); verify(false, false);
buttons[0].click(); buttons[1].click(); verify(true, true);
true
""")
precondition(result?.toBool() == true)
