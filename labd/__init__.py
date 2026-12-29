"""labd: the only component that talks to libvirt.

Standard library plus the distribution's libvirt bindings. It never imports the web
application and never accepts shell text, XML or host paths over its socket.
"""
PROTOCOL = 1
