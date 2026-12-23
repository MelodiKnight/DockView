#!/usr/bin/env python3
"""Adds DockView's menu to MacShell's menu bar. Safe to run again, for example after a MacShell update.

    install.py            add it
    install.py --remove   take it out again
    install.py --check    say whether it is there
"""
import os, re, shutil, sys, time

FILE = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "quickshell", "MacShell", "MacBar.qml")
BEGIN, END = "// [DockView menu", "// DockView menu]"


def block(indent, text):
    """Every added part stands between two marks, so it can be found and taken out again."""
    pad = " " * indent
    return "".join(pad + l + "\n" if l else "\n" for l in [BEGIN, *text.strip("\n").split("\n"), END])


ROOT = block(4, '''
// The app says what is in its menu (menu.json) and does what was chosen. Nothing is read while it is not running.
property var dockView: null
FileView {
    id: dockViewFile
    path: (Quickshell.env("XDG_RUNTIME_DIR") || "/tmp") + "/dockview/menu.json"
    printErrors: false
    watchChanges: true
    onFileChanged: reload()
    onLoaded: { try { root.dockView = JSON.parse(text()); } catch (err) { } }
    onLoadFailed: root.dockView = null
}
function dockViewActive() { return activeAppId === "local.dockview" && dockView !== null; }
function dockViewItems(list) {
    return list.map(function (e) {
        if (e.sep) return msep();
        var o = { kind: "item", label: e.l, shortcut: e.k || "", disabled: e.off === true, confirm: e.ask === true, stay: e.stay === true };
        if (e.c !== undefined) o.checked = e.c;
        if (e.dot) o.dot = e.dot;
        if (e.page) o.page = e.page;
        else if (e.do) o.run = function () { Quickshell.execDetached(["gapplication", "action", "local.dockview", "menu", "'" + e.do + "'"]); };
        return o;
    });
}
function dockViewPage(name) {
    var p = dockView ? dockView.pages[name] : null;
    if (!p) return menuModelFor("app");
    return [{ kind: "item", label: "\\u2039  " + p.title, shortcut: "", page: p.up || "main", back: true }, msep()].concat(dockViewItems(p.items));
}
''')
UI = block(16, '''
property string menuPage: ""        // open submenu of the DockView menu
function showMenuPage(name) { menuPage = name === "main" ? "" : name; menuModel = menuPage === "" ? root.menuModelFor("app") : root.dockViewPage(menuPage); }
Connections {
    target: root
    function onDockViewChanged() { if (ui.pop === "app" && root.activeAppId === "local.dockview") ui.showMenuPage(ui.menuPage || "main"); }
}
''')
# (text that must be in MacBar.qml exactly once, what is added, before or after it)
PLACES = [
    ("    function menuModelFor(name) {\n", ROOT, "before"),
    ("                property var menuModel: []\n", UI, "after"),
    ('                    m.push(mi(I18n.tr("About ") + n, "", function () { root.aboutActive(aw, n); }));\n', block(20, "if (root.dockViewActive()) { m.push(msep()); m = m.concat(root.dockViewItems(root.dockView.main)); }"), "after"),
    ('                    if (pop !== "" && pop !== "spot") toneT.restart();\n', block(20, 'menuPage = ""; if (pop === "app") dockViewFile.reload();'), "before"),
    ("                                        if (it.modelData.confirm === true && ui.armed !== it.modelData.label) {\n",
     block(40, 'if (it.modelData.page !== undefined) { ui.showMenuPage(it.modelData.page); return; }\nif (it.modelData.stay === true) { it.modelData.run(); return; }'), "before"),
    ("                                    id: sc\n", None, None),
    ("                                MouseArea {\n                                    id: ima\n", block(32, '''
Rectangle {     // colour of an entry
    visible: it.modelData.dot !== undefined
    anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter
    width: 12; height: 12; radius: 6
    color: visible ? it.modelData.dot : "transparent"
    border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.35)
}
'''), "before"),
    ('                                    text: it.isSep ? "" : (it.modelData.shortcut || "")\n', None, None),
]
ARROW = ('                                    text: it.isSep ? "" : (it.modelData.shortcut || "")\n',
         '                                    text: it.isSep ? "" : (it.modelData.shortcut || "") + (it.modelData.page !== undefined && !it.modelData.back ? "  \\u203A" : "")     // DockView menu: submenu arrow\n')
SHOWN = ('visible: !it.isSep && it.modelData.shortcut !== undefined && it.modelData.shortcut !== ""\n',
         'visible: !it.isSep && ((it.modelData.shortcut !== undefined && it.modelData.shortcut !== "") || (it.modelData.page !== undefined && !it.modelData.back))     // DockView menu: submenu arrow\n')


def without(s):
    s = re.sub(r"^[ ]*" + re.escape(BEGIN) + r"\n.*?^[ ]*" + re.escape(END) + r"\n", "", s, flags=re.S | re.M)
    for old, new in (ARROW, SHOWN): s = s.replace(new, old)
    return s


def with_menu(s):
    for mark, text, where in PLACES:
        if s.count(mark) != 1: sys.exit("This version of MacShell is built differently, so nothing was changed. Missing: " + mark.strip()[:70])
        if text: s = s.replace(mark, text + mark if where == "before" else mark + text)
    for old, new in (ARROW, SHOWN):
        if s.count(old) != 1: sys.exit("This version of MacShell is built differently, so nothing was changed.")
        s = s.replace(old, new)
    return s


def main():
    args = sys.argv[1:]
    path = next((a for a in args if not a.startswith("-")), FILE)
    with open(path) as f: now = f.read()
    if "--check" in args: print("there" if BEGIN in now else "not there"); return
    clean = without(now)
    new = clean if "--remove" in args else with_menu(clean)
    if new == now: print("nothing to change"); return
    if path == FILE:
        keep = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "dockview")
        os.makedirs(keep, exist_ok=True); copy = os.path.join(keep, time.strftime("MacBar-%Y%m%d-%H%M%S.qml")); shutil.copy2(path, copy); print("copy of the old file:", copy)
    with open(path + ".new", "w") as f: f.write(new)
    shutil.copymode(path, path + ".new"); os.replace(path + ".new", path)       # in one step, so MacShell never sees half a file
    if path == FILE:                                 # MacShell does not notice a replaced file by itself, only a touched one
        for f in (path, os.path.join(os.path.dirname(path), "shell.qml")): os.utime(f)
    print("removed" if "--remove" in args else "added")


if __name__ == "__main__": main()
