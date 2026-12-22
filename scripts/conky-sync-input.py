#!/usr/bin/python3
"""Route Settings clicks in the DeskTelemetry XWayland window."""
import ctypes as c
import os
import re
import select
import subprocess
import sys
import time

BUTTON_PRESS = 4
BUTTON_PRESS_MASK = 1 << 2


class ButtonEvent(c.Structure):
    _fields_ = [
        ("type", c.c_int), ("serial", c.c_ulong), ("send_event", c.c_int),
        ("display", c.c_void_p), ("window", c.c_ulong), ("root", c.c_ulong),
        ("subwindow", c.c_ulong), ("time", c.c_ulong), ("x", c.c_int),
        ("y", c.c_int), ("x_root", c.c_int), ("y_root", c.c_int),
        ("state", c.c_uint), ("button", c.c_uint),
    ]

x11 = c.CDLL("libX11.so.6")


def xfunction(name, result, *arguments):
    method = getattr(x11, name)
    method.restype = result
    method.argtypes = arguments
    return method


display_type, window_type, integer = c.c_void_p, c.c_ulong, c.c_int
open_display = xfunction("XOpenDisplay", display_type, c.c_char_p)
create = xfunction(
    "XCreateWindow", window_type, display_type, window_type, integer, integer,
    c.c_uint, c.c_uint, c.c_uint, integer, c.c_uint, c.c_void_p, c.c_ulong, c.c_void_p,
)
select_input = xfunction("XSelectInput", integer, display_type, window_type, c.c_long)
move = xfunction("XMoveResizeWindow", integer, display_type, window_type, integer, integer, c.c_uint, c.c_uint)
map_window = xfunction("XMapRaised", integer, display_type, window_type)
unmap_window = xfunction("XUnmapWindow", integer, display_type, window_type)
flush = xfunction("XFlush", integer, display_type)
geometry = xfunction(
    "XGetGeometry", integer, display_type, window_type, c.POINTER(window_type),
    c.POINTER(integer), c.POINTER(integer), *([c.POINTER(c.c_uint)] * 4),
)
connection = xfunction("XConnectionNumber", integer, display_type)
pending = xfunction("XPending", integer, display_type)
next_event = xfunction("XNextEvent", integer, display_type, c.c_void_p)

scale, padding = float(sys.argv[1]), int(sys.argv[2])
window_title, settings, profile = sys.argv[3:6]
for _ in range(100):
    info = subprocess.run(
        ["xwininfo", "-name", window_title], capture_output=True, env=dict(os.environ, LC_ALL="C"),
    )
    match = re.search(rb"Window id:\s+(0x[0-9a-fA-F]+)", info.stdout)
    if info.returncode == 0 and match:
        break
    time.sleep(0.2)
else:
    sys.exit("DeskTelemetry window could not be found.")
window = int(match[1], 16)
display = open_display(None)
if not display:
    sys.exit("Unable to open DeskTelemetry's X display.")

# InputOnly makes the child invisible. Conky continues to render the label.
gear = create(display, window, 0, 0, 1, 1, 0, 0, 2, None, 0, None)
select_input(display, gear, BUTTON_PRESS_MASK)
event = (c.c_long * 24)()
settings_process = None
previous = None
while True:
    root = window_type()
    x, y = integer(), integer()
    width, height, border, depth = (c.c_uint() for _ in range(4))
    if not geometry(display, window, *(c.byref(v) for v in (root, x, y, width, height, border, depth))):
        sys.exit("DeskTelemetry window was closed.")
    layout = width.value
    if layout != previous:
        gear_width = max(26, round(38 * scale))
        move(display, gear, max(0, width.value - padding - gear_width), max(0, padding - 2),
             gear_width + padding, max(40, round(42 * scale)))
        map_window(display, gear)
        flush(display)
        previous = layout

    select.select([connection(display)], [], [], 0.5)
    while pending(display):
        next_event(display, c.byref(event))
        mouse = ButtonEvent.from_buffer(event)
        if mouse.type != BUTTON_PRESS or mouse.button != 1:
            continue
        if mouse.window == gear:
            if settings_process is not None:
                settings_process.poll()  # Reap a finished activation process.
            settings_process = subprocess.Popen([settings, "--config", profile])
