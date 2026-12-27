"""Native Linux window for the local garage."""
import errno
import json
import os
import sys
from http.client import HTTPConnection
from threading import Thread

# Use GTK's own title bar, including when the X11 frame helper isn't running.
os.environ['GTK_CSD'] = '1'
import gi
gi.require_version('Gdk', '3.0')
gi.require_version('Gtk', '3.0')
gi.require_version('WebKit2', '4.1')
from gi.repository import Gdk, Gio, GLib, Gtk, WebKit2 as WebKit

# Desktop sessions do not always include locally installed builder CLIs.
os.environ['PATH'] += os.pathsep + os.path.expanduser('~/.local/bin')
import server

APP_ID = 'io.vybspace.Garage'
GLib.set_prgname(APP_ID)
Gdk.set_program_class(APP_ID)
GLib.set_application_name('VybSpace')


def start_garage():
    try:
        listener = server.open_server()
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
        # Share a running garage only when it serves this installation.
        connection = HTTPConnection('127.0.0.1', server.args.port, timeout=3)
        try:
            connection.request('POST', '/projects', b'{}', {
                'Origin': server.origin, 'Content-Type': 'application/json'})
            response = connection.getresponse()
            if response.status != 200 or json.load(response).get('folder') != str(server.agents):
                raise RuntimeError(f'Port {server.args.port} is in use by another application.')
        finally:
            connection.close()
        return None
    Thread(target=listener.serve_forever, daemon=True).start()
    return listener


def confirm_close(window, event):
    with server.lock:
        if not server.jobs:
            return False
    dialog = Gtk.MessageDialog(transient_for=window, modal=True, message_type=Gtk.MessageType.WARNING,
                               text='Stop active work and quit VybSpace?')
    dialog.format_secondary_text('Closing the garage will stop running agents and builders in all workspaces.')
    dialog.add_button('Keep open', Gtk.ResponseType.CANCEL)
    dialog.add_button('Stop and quit', Gtk.ResponseType.ACCEPT)
    dialog.set_default_response(Gtk.ResponseType.CANCEL)
    response = dialog.run()
    dialog.destroy()
    return response != Gtk.ResponseType.ACCEPT


def activate(app):
    if app.get_active_window():
        app.get_active_window().present()
        return
    Gtk.Settings.get_default().set_property('gtk-application-prefer-dark-theme', True)
    window = Gtk.ApplicationWindow(application=app, title='VybSpace', icon_name=APP_ID)
    window.set_default_size(1440, 900)
    try:
        listener = start_garage()
    except Exception as exc:
        dialog = Gtk.MessageDialog(transient_for=window, modal=True, message_type=Gtk.MessageType.ERROR,
                                   text='Could not open VybSpace', buttons=Gtk.ButtonsType.CLOSE)
        dialog.format_secondary_text(str(exc))
        dialog.run()
        dialog.destroy()
        window.destroy()
        return
    if listener:
        window.connect('delete-event', confirm_close)
        def stop(*_):
            listener.shutdown()
            listener.server_close()
            server.stop_jobs()
        app.connect('shutdown', stop)

    data = WebKit.WebsiteDataManager(base_data_directory=os.path.join(GLib.get_user_data_dir(), APP_ID),
                                     base_cache_directory=os.path.join(GLib.get_user_cache_dir(), APP_ID))
    context = WebKit.WebContext.new_with_website_data_manager(data)
    context.set_sandbox_enabled(True)
    view = WebKit.WebView.new_with_context(context)
    window.add(view)
    close = Gio.SimpleAction.new('close', None)
    close.connect('activate', lambda *_: window.close())
    window.add_action(close)
    app.set_accels_for_action('win.close', ['<Control>q', '<Control>w'])
    window.show_all()
    view.load_uri(server.origin + '/')
    window.present()


app = Gtk.Application(application_id=APP_ID)
app.connect('activate', activate)
sys.exit(app.run([]))
