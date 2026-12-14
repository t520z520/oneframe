# GTK defaults to XI2. The Linux CUA background button API sends core X11 events.
import os

if os.getenv("DISPLAY"):
    os.environ["GDK_CORE_DEVICE_EVENTS"] = "1"
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk

w = Gtk.Window(title="OneFrameTest")
w.set_default_size(540, 320)
box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
w.add(box)
menu = Gtk.MenuBar()
item = Gtk.MenuItem(label="Test")
menu.append(item)
sub = Gtk.Menu()
item.set_submenu(sub)
action = Gtk.MenuItem(label="Mark")
sub.append(action)
action.connect("activate", lambda *_: print("MARK", flush=True))
box.pack_start(menu, False, False, 0)
entry = Gtk.Entry()
entry.connect("changed", lambda obj: print("VALUE", obj.get_text(), flush=True))
entry.connect("activate", lambda *_: print("ENTER", flush=True))
box.pack_start(entry, False, False, 0)
area = Gtk.DrawingArea()
area.add_events(Gdk.EventMask.ALL_EVENTS_MASK)


def event(_, e):
    button = e.get_button()
    print(e.type.value_nick, button[1] if button[0] else 0, flush=True)


area.connect("event", event)
box.pack_start(area, True, True, 0)
w.show_all()
entry.grab_focus()
Gtk.main()
