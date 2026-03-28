# Eolie GTK4 Migration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Port the Eolie browser from GTK3/Handy to GTK4/libadwaita so it runs on modern GNOME (Ubuntu 24.04+).

**Architecture:** The migration is done in 7 sequential phases, each independently testable. Later phases depend on earlier ones. Each phase ends with a working (or at least launchable) browser so regressions are caught immediately.

**Tech Stack:** Python 3.12, GTK4, libadwaita, WebKit2 4.1, LibSoup 3.0, GObject Introspection, GSettings, GResource

**GitHub Repo:** https://github.com/siucdude/eolie-revival (private)

**How to run at any point:**
```bash
cd /home/siucdude/Documents/my_browser/eolie-master
python3 run_local.py 2>&1 | head -60
```

---

## ⚠️ IMPORTANT NOTES FOR AI AGENTS

- This is a **GUI application**. You cannot unit-test widgets in isolation easily. After each task, the real test is: **does `python3 run_local.py` launch without crashing?**
- Always read a file fully before editing it.
- Make small, targeted edits. Don't rewrite whole files.
- After each phase, commit to git with a clear message.
- The `run_local.py` launcher sets up all needed env vars — always use it to test.
- Check the terminal output for Python tracebacks. GTK warnings (yellow) are usually OK; Python exceptions (red) mean something is broken.

---

## Phase Overview

| Phase | What Changes | Risk | Est. Tasks |
|-------|-------------|------|-----------|
| 1 | Git branch + baseline verification | None | 3 |
| 2 | GDK API quick fixes + window signals | Low | 5 |
| 2B | **Remove removed base classes (EventBox, Bin)** | **High** | 4 |
| 3 | Handy → libadwaita | Medium | 5 |
| 4 | UI files update | Low | 4 |
| 5 | CSS update | Low | 3 |
| 6 | Event system refactor (incl. scroll, gestures, draw) | **High** | 12 |
| 7 | Menu + ListStore + ComboBox + dialog.run() | High | 10 |

> **⚠️ Phase 2B must be completed before Phase 3.** `Gtk.EventBox` and `Gtk.Bin` were fully removed in GTK4. Files that inherit them will crash on import — they must be fixed before any other work on those files.

---

## Phase 1: Setup & Baseline

**Goal:** Confirm the current code runs, create a working branch, establish what "working" looks like.

**Files:** None modified in this phase.

---

### Task 1.1: Verify current state runs

- [ ] **Step 1: Launch the browser**
```bash
cd /home/siucdude/Documents/my_browser/eolie-master
python3 run_local.py 2>&1 | head -80
```
Expected: Browser window opens. Some warnings in terminal are OK.

- [ ] **Step 2: Record what works**

Open the browser and manually confirm:
- [ ] Window opens
- [ ] Address bar visible
- [ ] Can type a URL and press Enter
- [ ] Page loads (try http://example.com)
- [ ] Back/forward buttons work

- [ ] **Step 3: Note any existing errors in terminal output**

Copy any Python tracebacks and save them — these are pre-existing bugs, not regressions from our changes.

---

### Task 1.2: Create a migration branch

- [ ] **Step 1: Check current git status**
```bash
cd /home/siucdude/Documents/my_browser/eolie-master
git status
git log --oneline -3
```

- [ ] **Step 2: Create and switch to migration branch**
```bash
git checkout -b gtk4-migration
```

- [ ] **Step 3: Verify branch**
```bash
git branch
```
Expected: `* gtk4-migration` is active.

---

### Task 1.3: Check what GTK4 packages are installed

- [ ] **Step 1: Check installed versions**
```bash
python3 -c "import gi; gi.require_version('Gtk', '4.0'); from gi.repository import Gtk; print('GTK4:', Gtk.MAJOR_VERSION, Gtk.MINOR_VERSION)"
python3 -c "import gi; gi.require_version('Adw', '1'); from gi.repository import Adw; print('libadwaita OK')"
python3 -c "import gi; gi.require_version('WebKit2', '4.1'); from gi.repository import WebKit2; print('WebKit2 OK')"
```

- [ ] **Step 2: Install missing packages if needed**
```bash
# If GTK4 or libadwaita missing:
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 libadwaita-1-dev
```

- [ ] **Step 3: Commit a notes file**
```bash
# Create a file recording the environment
echo "GTK4 migration started 2026-03-28
Python: $(python3 --version)
Ubuntu: $(lsb_release -d -s)" > docs/environment.txt
git add docs/environment.txt
git commit -m "chore: record migration environment baseline"
```

---

## Phase 2: GDK API Quick Fixes

**Goal:** Replace 8 removed GDK calls. These are the easiest changes and unblock Phase 3.

**Background:** In GTK4, `Gdk.Screen` is gone (use `Gdk.Display`), `Gdk.Window` is gone (use `Gdk.Surface`), and `add_provider_for_screen()` is replaced by `add_provider_for_display()`.

**Files to modify:**
- `eolie/application.py` (lines ~309-320) — `add_provider_for_screen` calls
- `eolie/utils.py` (line ~259) — `Gdk.Screen.get_default()`
- `eolie/widget_uri_entry.py` (lines ~106-109) — `add_provider_for_screen`
- `eolie/window.py` (lines ~205, 313) — `Gdk.WindowState`

---

### Task 2.1: Fix CSS provider calls in application.py

**Context:** GTK4 removed `Gtk.StyleContext.add_provider_for_screen()`. The new method is `Gtk.StyleContext.add_provider_for_display()`.

- [ ] **Step 1: Read the file to find the exact lines**
Read `eolie/application.py` and search for `add_provider_for_screen`.

- [ ] **Step 2: Replace the calls**

Find code like:
```python
screen = Gdk.Screen.get_default()
styleContext.add_provider_for_screen(screen, provider, ...)
```

Replace with:
```python
display = Gdk.Display.get_default()
Gtk.StyleContext.add_provider_for_display(display, provider, ...)
```

Note: `add_provider_for_display` is a static method on `Gtk.StyleContext`, called differently.

- [ ] **Step 3: Test**
```bash
python3 run_local.py 2>&1 | grep -i "screen\|display\|provider" | head -20
```
Expected: No `AttributeError` about screen.

- [ ] **Step 4: Commit**
```bash
git add eolie/application.py
git commit -m "fix: replace Gdk.Screen with Gdk.Display in CSS provider setup"
```

---

### Task 2.2: Fix CSS provider call in widget_uri_entry.py

- [ ] **Step 1: Read `eolie/widget_uri_entry.py` around lines 100-115**

- [ ] **Step 2: Apply same fix as Task 2.1**
Replace `add_provider_for_screen(Gdk.Screen.get_default(), ...)` with `Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), ...)`

- [ ] **Step 3: Test launch**
```bash
python3 run_local.py 2>&1 | head -30
```

- [ ] **Step 4: Commit**
```bash
git add eolie/widget_uri_entry.py
git commit -m "fix: replace Gdk.Screen with Gdk.Display in URI entry CSS"
```

---

### Task 2.3: Fix Gdk.Screen in utils.py

- [ ] **Step 1: Read `eolie/utils.py` around line 259**

- [ ] **Step 2: Find monitor detection code**

Find code like:
```python
screen = Gdk.Screen.get_default()
monitor = display.get_monitor_at_window(window.get_window())
```

Replace with GTK4 equivalent:
```python
display = Gdk.Display.get_default()
surface = window.get_surface()
monitor = display.get_monitor_at_surface(surface)
```

Or for simple scale factor:
```python
monitor = Gdk.Display.get_default().get_monitors().get_item(0)
```

- [ ] **Step 3: Test**
```bash
python3 run_local.py 2>&1 | head -30
```

- [ ] **Step 4: Commit**
```bash
git add eolie/utils.py
git commit -m "fix: replace Gdk.Screen with Gdk.Display in utils monitor detection"
```

---

### Task 2.4: Fix window-state-event and configure-event in window.py

**Context:** In GTK4, both `window-state-event` and `configure-event` signals are removed. GTK4 uses property notifications on the window itself instead.

- [ ] **Step 1: Read `eolie/window.py` fully**

- [ ] **Step 2: Find the removed signal connections**
```bash
grep -n "window-state-event\|configure-event\|WindowState" eolie/window.py
```

- [ ] **Step 3: Replace window-state-event**

Find:
```python
self.connect("window-state-event", self.__on_window_state_event)
def __on_window_state_event(self, widget, event):
    self.__window_state = event.new_window_state
    if event.changed_mask & Gdk.WindowState.MAXIMIZED:
        ...
```

Replace with:
```python
# GTK4: connect to surface state changes
self.connect("notify::default-width", self.__on_window_state_changed)
self.connect("notify::fullscreened", self.__on_fullscreen_changed)
self.connect("notify::maximized", self.__on_maximized_changed)

def __on_fullscreen_changed(self, window, param):
    is_fullscreen = window.is_fullscreen()
    # ... handle fullscreen state

def __on_maximized_changed(self, window, param):
    is_maximized = window.is_maximized()
    # ... handle maximized state
```

- [ ] **Step 4: Replace configure-event (window size tracking)**

Find:
```python
self.connect("configure-event", self.__on_configure_event)
def __on_configure_event(self, widget, event):
    # saves window size
```

Replace with:
```python
self.connect("notify::default-width", self.__on_size_changed)
self.connect("notify::default-height", self.__on_size_changed)

def __on_size_changed(self, window, param):
    width = window.get_default_size()[0]
    height = window.get_default_size()[1]
    # save size to settings
```

- [ ] **Step 5: Replace Gdk.WindowState enum references**

Find:
```python
Gdk.WindowState.FULLSCREEN
Gdk.WindowState.MAXIMIZED
```

Replace with GTK4 window methods:
```python
self.is_fullscreen()   # returns bool
self.is_maximized()    # returns bool
```

- [ ] **Step 6: Test**
```bash
python3 run_local.py 2>&1 | head -30
```
Try fullscreening (F11) and maximizing. Restart and verify window size is remembered.

- [ ] **Step 7: Commit**
```bash
git add eolie/window.py
git commit -m "fix: replace window-state-event and configure-event with GTK4 property notifications"
```

---

## Phase 2B: Remove Removed Base Classes (BLOCKER)

**Goal:** Fix files that inherit from `Gtk.EventBox` or `Gtk.Bin`, which were **completely removed in GTK4** and will crash on import.

**Background:**
- `Gtk.EventBox` was used in GTK3 to give non-window widgets their own event window so they could receive input events. In GTK4, all widgets receive events natively — EventBox is meaningless and gone.
- `Gtk.Bin` was a GTK3 base class for widgets that hold exactly one child. In GTK4, this concept merged into `Gtk.Widget` — use `set_child()` directly.

**Files to fix:**

| File | Inherits From | Fix |
|------|--------------|-----|
| `eolie/widget_uri_label.py` | `Gtk.EventBox` | Inherit `Gtk.Label` directly |
| `eolie/toolbar_title.py` | `Gtk.EventBox` | Inherit `Gtk.Box` or `Gtk.Widget` |
| `eolie/pages_manager_box.py` | `Gtk.EventBox` | Inherit `Gtk.Box` |
| `eolie/popover_uri_row.py` | `Gtk.EventBox` | Inherit `Gtk.ListBoxRow` or `Gtk.Box` |
| `eolie/toolbar_end.py` | `Gtk.Bin` | Inherit `Gtk.Box` |
| `eolie/widget_bookmark_rating.py` | `Gtk.Bin` | Inherit `Gtk.Box` |
| `eolie/dialog_credentials.py` | `Gtk.Bin` | Inherit `Gtk.Box` |
| `eolie/menu_scripts.py` | `Gtk.EventBox` | Inherit `Gtk.Box` |
| `eolie/menu_languages.py` | `Gtk.EventBox` | Inherit `Gtk.Box` |

---

### Task 2B.1: Fix Gtk.EventBox inheritors

- [ ] **Step 1: Confirm the full list**
```bash
grep -rn "Gtk.EventBox" eolie/ --include="*.py"
```

- [ ] **Step 2: For each file, apply this pattern**

For `widget_uri_label.py` (simplest case — it IS a label):
```python
# OLD:
class UriLabel(Gtk.EventBox):
    def __init__(self):
        Gtk.EventBox.__init__(self)
        label = Gtk.Label()
        self.add(label)  # EventBox holds the label

# NEW:
class UriLabel(Gtk.Label):
    def __init__(self):
        Gtk.Label.__init__(self)
        # No EventBox needed — label receives events directly
```

For container widgets (`toolbar_title.py`, `pages_manager_box.py`, `popover_uri_row.py`, `menu_scripts.py`, `menu_languages.py`):
```python
# OLD:
class MyWidget(Gtk.EventBox):
    def __init__(self):
        Gtk.EventBox.__init__(self)
        box = Gtk.Box()
        self.add(box)

# NEW:
class MyWidget(Gtk.Box):
    def __init__(self):
        Gtk.Box.__init__(self, orientation=Gtk.Orientation.VERTICAL)
        # child widgets go directly into self now
        # self.add(child) → self.append(child)  ← NOTE: append, not add!
```

**Important GTK4 change:** `widget.add(child)` is gone. Use `widget.append(child)` for boxes, or `widget.set_child(child)` for single-child widgets.

- [ ] **Step 3: Test after each file**
```bash
python3 -c "import sys; sys.path.insert(0,'eolie'); import widget_uri_label" 2>&1
python3 run_local.py 2>&1 | head -30
```

- [ ] **Step 4: Commit**
```bash
git add eolie/
git commit -m "fix: remove Gtk.EventBox inheritance - removed in GTK4"
```

---

### Task 2B.2: Fix Gtk.Bin inheritors

- [ ] **Step 1: Confirm the full list**
```bash
grep -rn "Gtk.Bin" eolie/ --include="*.py"
```

- [ ] **Step 2: For each file, replace Gtk.Bin with Gtk.Box**

```python
# OLD:
class MyWidget(Gtk.Bin):
    def __init__(self):
        Gtk.Bin.__init__(self)
        child = Gtk.Label()
        self.add(child)

# NEW:
class MyWidget(Gtk.Box):
    def __init__(self):
        Gtk.Box.__init__(self)
        child = Gtk.Label()
        self.append(child)  # append, not add!
```

Also replace any calls to `self.get_child()` (Bin API):
```python
# OLD: child = self.get_child()
# NEW: child = self.get_first_child()
```

- [ ] **Step 3: Test**
```bash
python3 run_local.py 2>&1 | head -30
```

- [ ] **Step 4: Commit**
```bash
git add eolie/
git commit -m "fix: remove Gtk.Bin inheritance - removed in GTK4"
```

---

### Task 2B.3: Replace all widget.add() calls with widget.append()

**Context:** `Gtk.Container.add()` was the GTK3 method to add children. In GTK4, containers are gone. Use:
- `box.append(child)` for `Gtk.Box`
- `widget.set_child(child)` for single-child widgets
- `scrolled_window.set_child(child)` for `Gtk.ScrolledWindow`

- [ ] **Step 1: Find all .add() calls**
```bash
grep -rn "\.add(" eolie/ --include="*.py" | grep -v "#\|__add\|add_action\|add_class\|add_controller\|add_provider\|add_filter\|add_signal\|add_shortcut"
```

- [ ] **Step 2: Replace each one appropriately**

Common patterns:
```python
# Box children:
box.add(child)         → box.append(child)
# Scrolled window:
scrolled.add(child)    → scrolled.set_child(child)
# Overlay:
overlay.add(child)     → overlay.set_child(child)  # or overlay.add_overlay(child)
# Window:
window.add(child)      → window.set_child(child)
```

- [ ] **Step 3: Test**
```bash
python3 run_local.py 2>&1 | head -40
```

- [ ] **Step 4: Commit**
```bash
git add eolie/
git commit -m "fix: replace Gtk.Container.add() with append()/set_child() for GTK4"
```

---

### Task 2B.4: Replace GestureMultiPress with GestureClick in helper_gestures.py

**Context:** `Gtk.GestureMultiPress` was renamed to `Gtk.GestureClick` in GTK4. This file is imported by `toolbar.py`, `menu_scripts.py`, `menu_languages.py`, `widget_uri_entry.py`, and `toolbar_actions.py` — so if it's broken, 5 files fail to import.

- [ ] **Step 1: Read `eolie/helper_gestures.py` fully**

- [ ] **Step 2: Find all GestureMultiPress references**
```bash
grep -n "GestureMultiPress" eolie/helper_gestures.py eolie/*.py
```

- [ ] **Step 3: Replace GestureMultiPress with GestureClick**

```python
# OLD:
gesture = Gtk.GestureMultiPress.new(widget)
gesture.connect("pressed", callback)

# NEW:
gesture = Gtk.GestureClick.new()
gesture.set_button(0)  # 0 = any button
widget.add_controller(gesture)
gesture.connect("pressed", callback)
```

Note: In GTK4, gestures are controllers that are added to widgets via `add_controller()`. They are no longer constructed with the widget as a parameter.

- [ ] **Step 4: Fix the GestureLongPress if present**

`Gtk.GestureLongPress` still exists in GTK4 — just verify the API is the same:
```bash
python3 -c "import gi; gi.require_version('Gtk','4.0'); from gi.repository import Gtk; g = Gtk.GestureLongPress.new(); print('OK')"
```

- [ ] **Step 5: Test all 5 importing files**
```bash
python3 run_local.py 2>&1 | grep -i "gesture\|multipress\|gestureclick" | head -20
```

- [ ] **Step 6: Commit**
```bash
git add eolie/helper_gestures.py
git commit -m "fix: replace Gtk.GestureMultiPress with Gtk.GestureClick (renamed in GTK4)"
```

---

## Phase 3: Handy → libadwaita

**Goal:** Replace the deprecated `libhandy` library with `libadwaita`, which is its GTK4 successor.

**Background:** Handy (libhandy) was a library of adaptive GNOME widgets for GTK3. libadwaita is the GTK4 replacement. The API is very similar — most `Handy.X` → `Adw.X`.

**Files to modify:**
- `eolie/application.py` — change `gi.require_version('Handy', '1')` and `Handy.init()`
- `eolie/toolbar.py` — `Handy.HeaderBar` → `Adw.HeaderBar`
- `eolie/window.py` — `Handy.ApplicationWindow` → `Adw.ApplicationWindow`
- `data/*.ui` files that reference `libhandy` — update requires tags

---

### Task 3.1: Update application.py imports

- [ ] **Step 1: Read `eolie/application.py` top section (first 50 lines)**

- [ ] **Step 2: Replace Handy import**

Find:
```python
gi.require_version("Handy", "1")
from gi.repository import Handy
```

Replace with:
```python
gi.require_version("Adw", "1")
from gi.repository import Adw
```

- [ ] **Step 3: Replace Handy.init()**

Find:
```python
Handy.init()
```

Replace with:
```python
Adw.init()
```

- [ ] **Step 4: Also update GTK version requirement**

Find:
```python
gi.require_version('Gtk', '3.0')
```

Replace with:
```python
gi.require_version('Gtk', '4.0')
```

- [ ] **Step 5: Test imports only**
```bash
python3 -c "import sys; sys.path.insert(0, '.'); from eolie.application import Application; print('Import OK')" 2>&1
```

- [ ] **Step 6: Commit**
```bash
git add eolie/application.py
git commit -m "feat: replace libhandy with libadwaita in application imports"
```

---

### Task 3.2: Update window.py class inheritance

- [ ] **Step 1: Read `eolie/window.py` top section**

- [ ] **Step 2: Replace class definition**

Find:
```python
from gi.repository import Handy
class Window(Handy.ApplicationWindow, WindowState):
    def __init__(self, ...):
        Handy.ApplicationWindow.__init__(self, ...)
```

Replace with:
```python
from gi.repository import Adw
class Window(Adw.ApplicationWindow, WindowState):
    def __init__(self, ...):
        Adw.ApplicationWindow.__init__(self, ...)
```

- [ ] **Step 3: Test**
```bash
python3 run_local.py 2>&1 | head -40
```

- [ ] **Step 4: Commit**
```bash
git add eolie/window.py
git commit -m "feat: migrate Window from Handy.ApplicationWindow to Adw.ApplicationWindow"
```

---

### Task 3.3: Update toolbar.py class inheritance

- [ ] **Step 1: Read `eolie/toolbar.py` fully**

- [ ] **Step 2: Replace Handy.HeaderBar**

Find:
```python
from gi.repository import Handy
class Toolbar(Handy.HeaderBar):
    def __init__(self, ...):
        Handy.HeaderBar.__init__(self, ...)
```

Replace with:
```python
from gi.repository import Adw
class Toolbar(Adw.HeaderBar):
    def __init__(self, ...):
        Adw.HeaderBar.__init__(self, ...)
```

- [ ] **Step 3: Fix pack_start() / pack_end() — API CHANGED**

`Adw.HeaderBar` wraps `Gtk.HeaderBar`. Check if `toolbar.py` calls `pack_start()` or `pack_end()`. These still exist but check their signatures:
```bash
grep -n "pack_start\|pack_end" eolie/toolbar.py
```
In GTK4/Adw, these are still available as `Adw.HeaderBar.pack_start(widget)` and `pack_end(widget)` — just ensure no extra arguments are passed.

- [ ] **Step 4: Fix set_custom_title() — REMOVED**

`set_custom_title()` was removed in `Adw.HeaderBar`. Replace it with:
```python
# OLD: self.set_custom_title(widget)
# NEW: self.set_title_widget(widget)
```
```bash
grep -n "custom_title\|set_title" eolie/toolbar.py
```

- [ ] **Step 5: Verify GestureMultiPress is already fixed**

`toolbar.py` imports `helper_gestures.py`. Phase 2B.4 must be completed before this step. Verify:
```bash
python3 -c "import sys; sys.path.insert(0,'.'); from eolie.toolbar import Toolbar; print('OK')" 2>&1
```

- [ ] **Step 6: Test**
```bash
python3 run_local.py 2>&1 | head -40
```
Verify the header bar is visible with all buttons.

- [ ] **Step 7: Commit**
```bash
git add eolie/toolbar.py
git commit -m "feat: migrate Toolbar from Handy.HeaderBar to Adw.HeaderBar"
```

---

### Task 3.4: Search and fix remaining Handy references

- [ ] **Step 1: Find all remaining Handy references**
```bash
grep -rn "Handy\|libhandy" eolie/ --include="*.py"
```

- [ ] **Step 2: Fix each remaining reference**
Each `Handy.X` becomes `Adw.X`. Common mappings:
- `Handy.PreferencesRow` → `Adw.PreferencesRow`
- `Handy.ActionRow` → `Adw.ActionRow`
- `Handy.PreferencesGroup` → `Adw.PreferencesGroup`

**⚠️ DO NOT use `Adw.Leaflet`** — it was deprecated in libadwaita 1.4 and removed in 1.5 (which ships on Ubuntu 24.04). If `Handy.Leaflet` appears, replace it with `Adw.NavigationSplitView` instead. However, a grep of this codebase confirms `Handy.Leaflet` is NOT actually used here, so this mapping can be ignored.

- [ ] **Step 3: Test**
```bash
python3 run_local.py 2>&1 | head -40
```

- [ ] **Step 4: Commit**
```bash
git add eolie/
git commit -m "feat: complete Handy → libadwaita migration in Python files"
```

---

### Task 3.5: Update UI files Handy references

- [ ] **Step 1: Find all .ui files with Handy references**
```bash
grep -rl "handy\|Handy\|HdyHeaderBar\|HdyApplicationWindow" data/ --include="*.ui"
```

- [ ] **Step 2: For each file found, replace the requires tag**

Find in each .ui file:
```xml
<requires lib="libhandy" version="0.0"/>
```
Replace with:
```xml
<requires lib="libadwaita" version="1.0"/>
```

Also replace widget class names:
- `HdyHeaderBar` → `AdwHeaderBar`
- `HdyApplicationWindow` → `AdwApplicationWindow`
- `HdyPreferencesWindow` → `AdwPreferencesWindow`

- [ ] **Step 3: Test**
```bash
python3 run_local.py 2>&1 | head -40
```

- [ ] **Step 4: Commit**
```bash
git add data/
git commit -m "feat: update UI files from libhandy to libadwaita"
```

---

## Phase 4: UI Files — GTK Version Update

**Goal:** Update all 26 `.ui` files to declare GTK4 compatibility.

**Background:** Every `.ui` file has a line like `<requires lib="gtk+" version="3.20"/>`. This must be changed to `4.0`. Some widget properties also changed between GTK3 and GTK4.

**Files to modify:** All files in `data/ui/` (or `data/`) with `.ui` extension.

---

### Task 4.1: Batch update GTK version in all UI files

- [ ] **Step 1: Find all UI files**
```bash
find /home/siucdude/Documents/my_browser/eolie-master/data -name "*.ui" | sort
```

- [ ] **Step 2: Update version requirement in all files at once**
```bash
cd /home/siucdude/Documents/my_browser/eolie-master
sed -i 's/<requires lib="gtk+" version="3\.[0-9]*"\/>/<requires lib="gtk+" version="4.0"\/>/g' data/**/*.ui data/*.ui 2>/dev/null || true
# Verify
grep -r 'requires lib="gtk+"' data/ --include="*.ui"
```
Expected: All lines now show `version="4.0"`

- [ ] **Step 3: Test**
```bash
python3 run_local.py 2>&1 | head -40
```

- [ ] **Step 4: Commit**
```bash
git add data/
git commit -m "chore: update all .ui files to require GTK 4.0"
```

---

### Task 4.2: Fix GtkFileChooserButton (removed in GTK4)

**Context:** `GtkFileChooserButton` was removed in GTK4. It must be replaced with a regular `GtkButton` that opens a `GtkFileChooserDialog` manually.

- [ ] **Step 1: Find UI files using it**
```bash
grep -rl "GtkFileChooserButton" data/ --include="*.ui"
```

- [ ] **Step 2: For each file, replace the widget**

Replace `GtkFileChooserButton` with a `GtkButton` with id like `download_chooser_button`.

- [ ] **Step 3: Find the Python code that reads this widget**
```bash
grep -rn "FileChooserButton\|file_chooser" eolie/ --include="*.py"
```

- [ ] **Step 4: Update Python code**

The Python code that used `widget.get_filename()` needs to open a `Gtk.FileChooserDialog` manually when the button is clicked.

Example replacement:
```python
def _on_choose_folder_clicked(self, button):
    dialog = Gtk.FileChooserDialog(
        title="Select Download Folder",
        parent=self.get_root(),
        action=Gtk.FileChooserAction.SELECT_FOLDER
    )
    dialog.add_button("_Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button("_Select", Gtk.ResponseType.ACCEPT)
    dialog.connect("response", self._on_folder_chosen)
    dialog.present()

def _on_folder_chosen(self, dialog, response):
    if response == Gtk.ResponseType.ACCEPT:
        folder = dialog.get_file().get_path()
        # use folder
    dialog.destroy()
```

- [ ] **Step 5: Test**
```bash
python3 run_local.py 2>&1 | head -40
```

- [ ] **Step 6: Commit**
```bash
git add eolie/ data/
git commit -m "fix: replace GtkFileChooserButton with FileChooserDialog pattern (GTK4)"
```

---

### Task 4.3: Fix GtkTreeViewColumn in UI files

**Context:** `GtkTreeView` and `GtkTreeViewColumn` still exist in GTK4 but are deprecated. For now, keep them working — a full migration to `Gtk.ListView` is optional and can be done later.

- [ ] **Step 1: Verify TreeView still works in GTK4**
```bash
python3 -c "import gi; gi.require_version('Gtk','4.0'); from gi.repository import Gtk; tv = Gtk.TreeView(); print('TreeView OK')"
```

- [ ] **Step 2: If warnings appear, note them but don't fix yet**

TreeView migration to ListView is complex and optional for initial GTK4 functionality.

- [ ] **Step 3: Commit notes**
```bash
echo "TreeView/ListStore: kept as-is for now (deprecated but functional in GTK4). Future work: migrate to Gtk.ListView + Gio.ListStore." >> docs/technical-debt.txt
git add docs/technical-debt.txt
git commit -m "docs: note TreeView as deferred technical debt"
```

---

### Task 4.4: Fix GtkScrolledWindow policy properties

**Context:** GTK4 changed how scrolled window policies work. Check for any issues.

- [ ] **Step 1: Test the app and scroll any list**
```bash
python3 run_local.py
```
Open bookmarks or history — scroll through the list. Check terminal for errors.

- [ ] **Step 2: Fix any `hscrollbar-policy`/`vscrollbar-policy` issues if found**

In GTK4 these work the same, but `Gtk.PolicyType` values are unchanged.

- [ ] **Step 3: Commit if any fixes were made**
```bash
git add eolie/ data/
git commit -m "fix: scrolled window policy compatibility for GTK4"
```

---

## Phase 5: CSS Updates

**Goal:** Update the GTK CSS files so styles render correctly under GTK4's CSS engine.

**Background:** GTK4 has a stricter CSS engine. Some GTK3 CSS pseudo-classes and color functions changed. The app CSS at `data/application.css` uses `@theme_*` variables and custom functions.

**Files to modify:**
- `data/application.css` (~8KB)

---

### Task 5.1: Audit CSS for GTK4 incompatibilities

- [ ] **Step 1: Read the full application.css**
Read `data/application.css`

- [ ] **Step 2: Note these GTK3-only patterns that may need fixing:**
  - `shade(@theme_bg_color, 1.3)` — GTK4 uses `mix()` instead of `shade()`
  - `alpha(@theme_fg_color, 0.5)` — use `rgba()` instead
  - `@define-color` — still works in GTK4
  - `-gtk-icon-source` — removed in GTK4, use standard `background-image` or icon names
  - `GtkWindow`, `GtkButton` etc. as CSS type selectors — still work but check specifics

- [ ] **Step 3: Run app and check visual rendering**
```bash
python3 run_local.py
```
Look for obviously broken styling (invisible buttons, wrong colors, missing backgrounds).

---

### Task 5.2: Fix shade() and alpha() CSS functions

- [ ] **Step 1: Find all uses**
```bash
grep -n "shade(\|alpha(" data/application.css
```

- [ ] **Step 2: Replace shade() with mix()**

GTK4 CSS uses standard CSS functions:
- `shade(@color, 1.3)` → `mix(@color, white, 0.3)` (for brightening) or `mix(@color, black, 0.3)` (for darkening)
- `alpha(@color, 0.5)` → use the color with an alpha value: if `@color` is `#rgb`, use `rgba(r,g,b,0.5)`

Since these use CSS variables, a simpler approach:
```css
/* Instead of: border-color: shade(@theme_bg_color, 0.8); */
/* Use: */
border-color: @borders;  /* GTK4 provides @borders variable */
```

Reference GTK4 color variables:
- `@window_bg_color` — window background
- `@window_fg_color` — window foreground
- `@view_bg_color` — content area background
- `@accent_color` — theme accent
- `@borders` — border color
- `@headerbar_bg_color` — header bar background

- [ ] **Step 3: Test after each change**
```bash
python3 run_local.py
```

- [ ] **Step 4: Commit**
```bash
git add data/application.css
git commit -m "fix: update CSS color functions for GTK4 (shade→mix, alpha→rgba)"
```

---

### Task 5.3: Fix any removed CSS properties

- [ ] **Step 1: Search for removed GTK3 CSS properties**
```bash
grep -n "engine:\|border-radius-topleft\|border-radius-bottomleft\|padding-top\|background-image: -gtk" data/application.css
```

- [ ] **Step 2: Remove or replace each**
  - `engine: clearlooks;` → remove entirely
  - `-gtk-icon-source` → replace with `background-image: url("icon.png")` or remove

- [ ] **Step 3: Test**
```bash
python3 run_local.py
```

- [ ] **Step 4: Commit**
```bash
git add data/application.css
git commit -m "fix: remove GTK3-only CSS properties for GTK4 compatibility"
```

---

## Phase 6: Event System Migration

**Goal:** Replace all 7 deprecated GTK3 event signals with GTK4 event controllers.

**Background — Why this changed:**
In GTK3, widgets had direct "signals" for raw input events: `button-press-event`, `key-press-event`, `motion-notify-event`. In GTK4, these are removed. Instead, you attach "event controllers" to widgets. The logic is the same but the wiring is different.

**The pattern:**
```python
# GTK3 (OLD — BROKEN IN GTK4):
widget.connect("button-press-event", self._on_button_press)
def _on_button_press(self, widget, event):
    if event.button == 3:  # right click
        ...

# GTK4 (NEW):
gesture = Gtk.GestureClick.new()
gesture.set_button(0)  # 0 = any button
gesture.connect("pressed", self._on_button_press)
widget.add_controller(gesture)
def _on_button_press(self, gesture, n_press, x, y):
    if gesture.get_current_button() == 3:  # right click
        ...
```

**Files to modify:**
1. `eolie/webview_signals.py` — `button-press-event`
2. `eolie/pages_manager_box.py` — `key-press-event`, `button-press-event`
3. `eolie/widget_find.py` — `key-press-event`
4. `eolie/window.py` — `motion-notify-event`
5. `eolie/menu_move_to.py` — `enter-notify-event`, `leave-notify-event`
6. `eolie/widget_uri_label.py` — `enter-notify-event`
7. `eolie/popover_uri_row.py` — `enter-notify-event`, `leave-notify-event`

---

### Task 6.1: Migrate button-press-event in webview_signals.py

This is the most critical one — it controls right-click context menus and mouse interactions on the web page.

- [ ] **Step 1: Read `eolie/webview_signals.py` fully**

- [ ] **Step 2: Find the button-press-event handler**
```bash
grep -n "button-press-event\|_on_button_press" eolie/webview_signals.py
```

- [ ] **Step 3: Replace connection**

Find:
```python
self.connect("button-press-event", self.__on_button_press)
```

Replace with (add this in `__init__` after the connect block):
```python
gesture = Gtk.GestureClick.new()
gesture.set_button(0)  # 0 means any button
gesture.connect("pressed", self.__on_button_press)
self.add_controller(gesture)
```

- [ ] **Step 4: Update the handler signature**

Old signature:
```python
def __on_button_press(self, widget, event):
    if event.button == 3:
        ...
    if event.type == Gdk.EventType.DOUBLE_BUTTON_PRESS:
        ...
```

New signature:
```python
def __on_button_press(self, gesture, n_press, x, y):
    button = gesture.get_current_button()
    if button == 3:  # right click
        ...
    if n_press == 2:  # double click
        ...
```

- [ ] **Step 5: Test**
```bash
python3 run_local.py
```
Load a page and right-click — verify context menu appears.

- [ ] **Step 6: Commit**
```bash
git add eolie/webview_signals.py
git commit -m "fix: migrate button-press-event to GestureClick in webview_signals"
```

---

### Task 6.2: Migrate key-press-event in widget_find.py

This handles keyboard shortcuts in the find-in-page bar (Escape to close, Enter to find next).

- [ ] **Step 1: Read `eolie/widget_find.py` fully**

- [ ] **Step 2: Find the key-press-event handler**
```bash
grep -n "key-press-event\|_on_key_press" eolie/widget_find.py
```

- [ ] **Step 3: Replace connection**

Find:
```python
self.__search_entry.connect("key-press-event", self.__on_key_press)
```

Replace with:
```python
key_controller = Gtk.EventControllerKey.new()
key_controller.connect("key-pressed", self.__on_key_press)
self.__search_entry.add_controller(key_controller)
```

- [ ] **Step 4: Update handler signature**

Old:
```python
def __on_key_press(self, widget, event):
    if event.keyval == Gdk.KEY_Escape:
        ...
    if event.keyval == Gdk.KEY_Return:
        ...
```

New:
```python
def __on_key_press(self, controller, keyval, keycode, state):
    if keyval == Gdk.KEY_Escape:
        ...
    if keyval == Gdk.KEY_Return:
        ...
    return False  # Important: return False to allow other handlers
```

- [ ] **Step 5: Test**
Open the browser, press Ctrl+F for find, type something, press Escape.

- [ ] **Step 6: Commit**
```bash
git add eolie/widget_find.py
git commit -m "fix: migrate key-press-event to EventControllerKey in find widget"
```

---

### Task 6.3: Migrate events in pages_manager_box.py

This handles the sidebar panel where all open tabs are listed.

- [ ] **Step 1: Read `eolie/pages_manager_box.py`**

- [ ] **Step 2: Find and migrate key-press-event**
Same pattern as Task 6.2.

- [ ] **Step 3: Find and migrate button-press-event**
Same pattern as Task 6.1.

- [ ] **Step 4: Test**
```bash
python3 run_local.py
```
Open the sidebar — click on tabs, type in the search box.

- [ ] **Step 5: Commit**
```bash
git add eolie/pages_manager_box.py
git commit -m "fix: migrate event signals to controllers in pages_manager_box"
```

---

### Task 6.4: Migrate motion-notify-event in window.py

This tracks mouse movement for auto-hiding the toolbar.

- [ ] **Step 1: Read `eolie/window.py` around the motion-notify-event connection**

- [ ] **Step 2: Replace connection**

Find:
```python
self.connect("motion-notify-event", self.__on_motion_notify)
```

Replace with:
```python
motion_controller = Gtk.EventControllerMotion.new()
motion_controller.connect("motion", self.__on_motion_notify)
self.add_controller(motion_controller)
```

- [ ] **Step 3: Update handler signature**

Old:
```python
def __on_motion_notify(self, widget, event):
    x, y = event.x, event.y
```

New:
```python
def __on_motion_notify(self, controller, x, y):
    # x, y are already parameters
```

- [ ] **Step 4: Test**
```bash
python3 run_local.py
```
Move the mouse over the window.

- [ ] **Step 5: Commit**
```bash
git add eolie/window.py
git commit -m "fix: migrate motion-notify-event to EventControllerMotion in window"
```

---

### Task 6.5: Migrate enter/leave-notify-event in widget_uri_label.py

This handles hover effects on the URL label.

- [ ] **Step 1: Read `eolie/widget_uri_label.py`**

- [ ] **Step 2: Replace enter/leave-notify-event**

Find:
```python
self.connect("enter-notify-event", self.__on_enter)
self.connect("leave-notify-event", self.__on_leave)
```

Replace with:
```python
motion_controller = Gtk.EventControllerMotion.new()
motion_controller.connect("enter", self.__on_enter)
motion_controller.connect("leave", self.__on_leave)
self.add_controller(motion_controller)
```

- [ ] **Step 3: Update handler signatures**

Old:
```python
def __on_enter(self, widget, event): ...
def __on_leave(self, widget, event): ...
```

New:
```python
def __on_enter(self, controller, x, y): ...
def __on_leave(self, controller): ...
```

- [ ] **Step 4: Test**
```bash
python3 run_local.py
```
Hover over the URL label in the toolbar.

- [ ] **Step 5: Commit**
```bash
git add eolie/widget_uri_label.py
git commit -m "fix: migrate enter/leave-notify-event to EventControllerMotion in URI label"
```

---

### Task 6.6: Migrate enter/leave-notify-event in popover_uri_row.py and menu_move_to.py

Same pattern as Task 6.5. Apply to both files.

- [ ] **Step 1: Read both files**
- [ ] **Step 2: Apply EventControllerMotion pattern**
- [ ] **Step 3: Test**
- [ ] **Step 4: Commit**
```bash
git add eolie/popover_uri_row.py eolie/menu_move_to.py
git commit -m "fix: migrate hover events to EventControllerMotion in popover and menu"
```

---

### Task 6.7: Migrate scroll-event in webview_signals.py and webview_artwork.py

**Context:** `scroll-event` is removed in GTK4. Replace with `Gtk.EventControllerScroll`.

- [ ] **Step 1: Find all scroll-event connections**
```bash
grep -rn "scroll-event" eolie/ --include="*.py"
```

- [ ] **Step 2: Replace in each file**

```python
# OLD:
self.connect("scroll-event", self.__on_scroll)
def __on_scroll(self, widget, event):
    if event.direction == Gdk.ScrollDirection.UP:
        ...
    delta_x, delta_y = event.get_scroll_deltas()

# NEW:
scroll_controller = Gtk.EventControllerScroll.new(
    Gtk.EventControllerScrollFlags.BOTH_AXES
)
scroll_controller.connect("scroll", self.__on_scroll)
self.add_controller(scroll_controller)

def __on_scroll(self, controller, dx, dy):
    if dy < 0:  # scroll up
        ...
    # dx, dy are the deltas directly
```

- [ ] **Step 3: Test**
```bash
python3 run_local.py
```
Load a web page and scroll with the mouse wheel.

- [ ] **Step 4: Commit**
```bash
git add eolie/webview_signals.py eolie/webview_artwork.py
git commit -m "fix: migrate scroll-event to EventControllerScroll in webview"
```

---

### Task 6.8: Fix do_draw(), do_get_preferred_width(), and Gdk.Color in widget_label_indicator.py

**Context:** Three GTK3 virtual methods/APIs were removed in GTK4:
- `do_draw(self, cr)` → GTK4 uses snapshot-based rendering via `do_snapshot()`
- `do_get_preferred_width(self)` → GTK4 uses `do_measure()`
- `Gdk.Color` + `Gdk.cairo_set_source_color()` → use `Gdk.RGBA` + `cr.set_source_rgba()`

This file draws small indicator dots in the sidebar. If not fixed, the sidebar will fail to render.

- [ ] **Step 1: Read `eolie/widget_label_indicator.py` fully**

- [ ] **Step 2: Replace do_draw with do_snapshot**

```python
# OLD:
def do_draw(self, cr):
    Gdk.cairo_set_source_color(cr, color)
    cr.arc(x, y, radius, 0, 2 * math.pi)
    cr.fill()

# NEW: GTK4 uses snapshots with Cairo still available via snapshot.append_cairo()
def do_snapshot(self, snapshot):
    width = self.get_width()
    height = self.get_height()
    rect = Graphene.Rect().init(0, 0, width, height)
    cr = snapshot.append_cairo(rect)
    # cr is a cairo context — same drawing commands work here:
    rgba = self.__color  # must be Gdk.RGBA now
    cr.set_source_rgba(rgba.red, rgba.green, rgba.blue, rgba.alpha)
    cr.arc(x, y, radius, 0, 2 * math.pi)
    cr.fill()
```

Add import at top of file:
```python
import gi
gi.require_version('Graphene', '1.0')
from gi.repository import Graphene
```

- [ ] **Step 3: Replace do_get_preferred_width with do_measure**

```python
# OLD:
def do_get_preferred_width(self):
    return minimum, natural  # two values

# NEW:
def do_measure(self, orientation, for_size):
    if orientation == Gtk.Orientation.HORIZONTAL:
        return minimum, natural, -1, -1  # min, nat, min_baseline, nat_baseline
    else:
        return minimum, natural, -1, -1
```

Check if `toolbar_end.py` and `toolbar_title.py` also override `do_get_preferred_width` — if so, apply the same fix.

- [ ] **Step 4: Replace Gdk.Color with Gdk.RGBA**

```python
# OLD:
color = Gdk.Color()
Gdk.Color.parse(color_string)
Gdk.cairo_set_source_color(cr, color)

# NEW:
rgba = Gdk.RGBA()
rgba.parse(color_string)
cr.set_source_rgba(rgba.red, rgba.green, rgba.blue, rgba.alpha)
```

- [ ] **Step 5: Test**
```bash
python3 run_local.py
```
Open the sidebar — verify indicator dots appear.

- [ ] **Step 6: Commit**
```bash
git add eolie/widget_label_indicator.py eolie/toolbar_end.py eolie/toolbar_title.py
git commit -m "fix: replace do_draw/do_get_preferred_width/Gdk.Color with GTK4 equivalents"
```

---

### Task 6.9: Phase 6 integration test

- [ ] **Step 1: Run full browser test**
```bash
python3 run_local.py
```

- [ ] **Step 2: Test all interactions manually**
- [ ] Right-click on a web page → context menu appears
- [ ] Click the address bar and type → suggestions appear
- [ ] Press Ctrl+F → find bar opens, Escape closes it
- [ ] Open sidebar → click on tabs
- [ ] Hover over links → URL preview shows in bottom bar

- [ ] **Step 3: Fix any remaining event-related errors from terminal output**

- [ ] **Step 4: Final commit for phase**
```bash
git add eolie/
git commit -m "feat: complete Phase 6 - event system migration to GTK4 controllers"
```

---

## Phase 7: Menu + ListStore + ComboBox Replacement

**Goal:** Replace the last GTK3-specific widget patterns: old-style menus, ListStore completions, and ComboBox dropdowns.

---

### Task 7.1: Replace Gtk.Menu in menu_move_to.py

**Context:** `Gtk.Menu` is completely removed in GTK4. The `menu_move_to.py` file creates a custom Gtk.Menu for switching between windows. It must be replaced with a `Gtk.Popover`.

- [ ] **Step 1: Read `eolie/menu_move_to.py` fully**

- [ ] **Step 2: Understand what it does**
It creates a menu listing all open windows and lets the user move a tab to a different window.

- [ ] **Step 3: Replace Gtk.Menu with Gtk.Popover + Gtk.Box + Gtk.Button**

New approach:
```python
class MoveToMenu(Gtk.Popover):
    def __init__(self, ...):
        Gtk.Popover.__init__(self)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.set_child(box)
        # For each window:
        button = Gtk.Button(label="Window N")
        button.connect("clicked", self._on_window_selected, window_id)
        box.append(button)
```

- [ ] **Step 4: Update any code that calls `menu.popup()` or `menu.popup_at_widget()`**

In GTK4 Popovers: use `popover.set_parent(widget)` then `popover.popup()`.

- [ ] **Step 5: Test**
```bash
python3 run_local.py
```
Open two browser windows, then try to move a tab from one to the other.

- [ ] **Step 6: Commit**
```bash
git add eolie/menu_move_to.py
git commit -m "fix: replace Gtk.Menu with Gtk.Popover in MoveToMenu (GTK4)"
```

---

### Task 7.2: Replace Gtk.MenuItem in widget_uri_entry.py

**Context:** The URL entry bar has a custom right-click menu that adds a "Paste and load" option. In GTK4, `Gtk.MenuItem` doesn't exist.

- [ ] **Step 1: Read `eolie/widget_uri_entry.py` around line 425-440**

- [ ] **Step 2: Find the populate-popup handler**

Find code like:
```python
self.connect("populate-popup", self.__on_populate_popup)
def __on_populate_popup(self, entry, menu):
    item = Gtk.MenuItem.new_with_label(_("Paste and load"))
    item.connect("activate", self.__on_paste_and_load)
    menu.append(item)
    menu.show_all()
```

- [ ] **Step 3: Replace with GTK4 approach**

GTK4 `Gtk.Entry` has no `populate-popup`. Instead, use a separate button or modify the entry's extra menu:
```python
# Add extra actions to entry context menu:
action_group = Gio.SimpleActionGroup()
action = Gio.SimpleAction.new("paste-and-load", None)
action.connect("activate", self.__on_paste_and_load)
action_group.add_action(action)
self.insert_action_group("entry", action_group)

# Add to entry's extra menu:
menu_model = Gio.Menu()
menu_model.append(_("Paste and load"), "entry.paste-and-load")
self.set_extra_menu(menu_model)
```

- [ ] **Step 4: Test**
```bash
python3 run_local.py
```
Right-click the address bar — "Paste and load" should appear in the menu.

- [ ] **Step 5: Commit**
```bash
git add eolie/widget_uri_entry.py
git commit -m "fix: replace Gtk.MenuItem with Gio.Menu entry extra menu (GTK4)"
```

---

### Task 7.3: Update Gtk.ListStore completion in widget_uri_entry.py

**Context:** The address bar uses `Gtk.EntryCompletion` + `Gtk.ListStore` for URL suggestions. This still works in GTK4 (though deprecated) — verify it works before considering replacement.

- [ ] **Step 1: Test URL completion**
```bash
python3 run_local.py
```
Click address bar, type a partial URL — do suggestions appear?

- [ ] **Step 2: If completion crashes, check error**
```bash
python3 run_local.py 2>&1 | grep -i "completion\|liststore\|treemodel"
```

- [ ] **Step 3: If it works, leave it as-is (it's deprecated but functional)**
```bash
echo "EntryCompletion + ListStore: deprecated but functional in GTK4. Deferred migration." >> docs/technical-debt.txt
git add docs/technical-debt.txt
git commit -m "docs: note EntryCompletion as deferred technical debt"
```

- [ ] **Step 4: If it crashes, replace with a simple Popover-based completion**

Create a `Gtk.Popover` that shows suggestions as a `Gtk.ListBox` below the entry. Connect to the `changed` signal of the entry to update suggestions.

---

### Task 7.4: Replace Gtk.ComboBoxText in dialog_settings.py and popover_uri.py

**Context:** `Gtk.ComboBoxText` still exists in GTK4 as a compatibility widget but is deprecated. `Gtk.DropDown` is the replacement.

- [ ] **Step 1: Test if ComboBoxText works at all**
```bash
python3 run_local.py
```
Open Settings (hamburger menu → Preferences). Do the dropdowns work?

- [ ] **Step 2: If they work, document as deferred**
```bash
echo "ComboBoxText: deprecated but functional in GTK4. Future: replace with Gtk.DropDown." >> docs/technical-debt.txt
```

- [ ] **Step 3: If a ComboBoxText crashes, replace that specific one with Gtk.DropDown**

GTK4 `Gtk.DropDown` example:
```python
# Create model
model = Gtk.StringList.new(["Option 1", "Option 2", "Option 3"])
# Create dropdown
dropdown = Gtk.DropDown.new(model, None)
dropdown.set_selected(0)  # default selection
# Get selected value:
selected_idx = dropdown.get_selected()
selected_str = model.get_string(selected_idx)
```

- [ ] **Step 4: Commit any fixes**
```bash
git add eolie/
git commit -m "fix: replace crashing ComboBoxText widgets with Gtk.DropDown"
```

---

### Task 7.5: Replace dialog.run() with async dialog pattern (BLOCKER)

**Context:** `Gtk.Dialog.run()` was a blocking/synchronous call in GTK3 that waited for the user to respond before continuing. In GTK4, this is **completely removed**. There are 12+ call sites across the codebase. Every dialog that uses `run()` will crash in GTK4.

**Files with dialog.run():**
```bash
grep -rn "\.run()" eolie/ --include="*.py" | grep -v "#"
```
Expected files: `container_stack.py`, `popover_uri.py`, `application.py`, `webview_signals.py`, `toolbar_end.py`, `dialog_modify_ua.py`, `menu_sites.py`, `dialog_import_bookmarks.py`

**The GTK4 pattern:**

```python
# OLD (GTK3):
dialog = Gtk.FileChooserDialog(...)
response = dialog.run()  # BLOCKS until user responds
if response == Gtk.ResponseType.ACCEPT:
    filename = dialog.get_filename()
dialog.destroy()

# NEW (GTK4):
dialog = Gtk.FileChooserDialog(...)
dialog.connect("response", self.__on_dialog_response)
dialog.present()  # shows dialog and returns immediately

def __on_dialog_response(self, dialog, response):
    if response == Gtk.ResponseType.ACCEPT:
        filename = dialog.get_file().get_path()
    dialog.destroy()
```

**Key differences:**
- `dialog.run()` → `dialog.present()`
- The code after `run()` moves into a `response` signal callback
- `dialog.get_filename()` → `dialog.get_file().get_path()` (GTK4 file choosers return `Gio.File`)
- `dialog.destroy()` still works the same

- [ ] **Step 1: Find all dialog.run() call sites**
```bash
grep -rn "\.run()" eolie/ --include="*.py" | grep -v "#\|main_loop\|GLib"
```

- [ ] **Step 2: Convert each site to the async pattern**

For each file, read it fully, then refactor the dialog-opening function to:
1. Create the dialog
2. Connect a `response` callback
3. Call `dialog.present()`
4. Move the post-dialog logic into the response callback

- [ ] **Step 3: Test each dialog**
```bash
python3 run_local.py
```
Manually trigger each dialog that was changed and confirm it opens and responds correctly.

- [ ] **Step 4: Commit**
```bash
git add eolie/
git commit -m "fix: replace Gtk.Dialog.run() with async present()/response pattern (GTK4)"
```

---

### Task 7.6: Fix Gtk.Clipboard in widget_uri_entry.py

**Context:** `Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).wait_for_text()` is removed in GTK4. The GTK4 clipboard API is async-only and accessed via `Gdk.Display`.

- [ ] **Step 1: Read `eolie/widget_uri_entry.py` around lines 425-445**

- [ ] **Step 2: Find the clipboard read**
```bash
grep -n "Clipboard\|clipboard\|SELECTION" eolie/widget_uri_entry.py
```

- [ ] **Step 3: Replace with GTK4 async clipboard read**

```python
# OLD:
clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
text = clipboard.wait_for_text()
if text:
    self.__on_paste_and_load(text)

# NEW:
clipboard = Gdk.Display.get_default().get_clipboard()
clipboard.read_text_async(None, self.__on_clipboard_text_ready)

def __on_clipboard_text_ready(self, clipboard, result):
    try:
        text = clipboard.read_text_finish(result)
        if text:
            self.__on_paste_and_load(text)
    except Exception as e:
        print("Clipboard read failed:", e)
```

- [ ] **Step 4: Check for other Clipboard usage in the codebase**
```bash
grep -rn "Clipboard\|clipboard" eolie/ --include="*.py" | grep -v "#"
```

- [ ] **Step 5: Fix each remaining site with the same async pattern**

- [ ] **Step 6: Test**
```bash
python3 run_local.py
```
Copy some text, then right-click the address bar and select "Paste and load".

- [ ] **Step 7: Commit**
```bash
git add eolie/widget_uri_entry.py
git commit -m "fix: replace Gtk.Clipboard with async Gdk.Display.get_clipboard() (GTK4)"
```

---

### Task 7.7: Final integration test and cleanup

- [ ] **Step 1: Full browser test**
```bash
python3 run_local.py 2>&1 | tee /tmp/eolie-test.log
```
Let the browser run for 5 minutes, try all features:
- [ ] Browse a website
- [ ] Open a new tab
- [ ] Use bookmarks
- [ ] Open settings dialog
- [ ] Use find-in-page
- [ ] Try downloads (if a download link is available)

- [ ] **Step 2: Check for remaining GTK3 deprecation warnings**
```bash
grep -i "deprecat\|gtk3\|warning" /tmp/eolie-test.log | grep -v "^$"
```

- [ ] **Step 3: Fix any critical warnings that indicate broken functionality**

- [ ] **Step 4: Push to GitHub**
```bash
git push -u origin gtk4-migration
```

- [ ] **Step 5: Create a summary commit**
```bash
git commit --allow-empty -m "feat: complete GTK4 migration - Eolie now runs on GTK4/libadwaita

Changes made:
- GDK: Gdk.Screen → Gdk.Display, add_provider_for_screen → add_provider_for_display
- Handy → libadwaita: HeaderBar, ApplicationWindow
- All 26 UI files updated to GTK 4.0
- CSS updated for GTK4 engine
- Event system: 7 event signals → EventControllers/Gestures
- Menu system: Gtk.Menu → Gtk.Popover
- Entry context menu: Gtk.MenuItem → Gio.Menu extra menu

Known remaining tech debt: EntryCompletion, ComboBoxText, TreeView (functional but deprecated)"
git push origin gtk4-migration
```

---

## Summary: What Each Phase Produces

| Phase | Deliverable | How to Verify |
|-------|------------|---------------|
| 1 | Baseline + branch | Browser runs as before |
| 2 | GDK + window signal fixes | No AttributeError about Screen/Window/signals |
| 2B | EventBox/Bin/add() removed | App imports without crash on startup |
| 3 | libadwaita header/window | Window + header bar render |
| 4 | UI files updated | No GTK version mismatch errors |
| 5 | CSS working | App looks correct visually |
| 6 | All input + drawing works | Click, scroll, type, hover, sidebar dots render |
| 7 | All dialogs + widgets working | Settings, menus, address bar, file choosers all work |

## Known Deferred Items (Not in this plan)

- **Content Blocker format** — needs WebKit2 4.1 compatible JSON filter rules
- **Firefox Sync** — needs `PyFxA` package (`pip3 install PyFxA`)
- **GStreamer** — audio/video playback needs testing
- **ListView migration** — replace deprecated TreeView with modern ListView
- **DropDown migration** — replace remaining ComboBoxText with Gtk.DropDown
- **Flatpak manifest** — for one-click installation

---

*Plan written: 2026-03-28 | Repo: github.com/siucdude/eolie-revival*
