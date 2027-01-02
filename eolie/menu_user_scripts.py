# Copyright (c) 2026 ExColo <hello@eolie.io>
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <http://www.gnu.org/licenses/>.


from gettext import gettext as _

from gi.repository import Gtk, Pango

from eolie.define import App
from eolie.user_script import clean
from eolie.user_script_install import host_name


class UserScriptsMenu(Gtk.Box):
    """
        The user scripts of a page, with the commands they add
    """

    @staticmethod
    def scripts_for(webview):
        """
            The scripts for the page, those switched off too
            @param webview as WebView
            @return [StoredScript]
        """
        running = webview.running_user_scripts
        # Not webview.uri: it has no last slash, and a pattern needs it
        uri = webview.get_uri() or ""
        # matches() does not try regular expressions: a script that is off
        # and has only those is known by where it ran
        host = host_name(uri)
        return [stored for stored in App().user_scripts.scripts
                if stored.id in running or (
                    (stored.script.matches(uri) or
                     not stored.enabled and host in stored.hosts) and
                    (stored.private or not webview.is_ephemeral))]

    def __init__(self, scripts, webview):
        """
            Init menu
            @param scripts as [StoredScript]
            @param webview as WebView
        """
        Gtk.Box.__init__(self, orientation=Gtk.Orientation.VERTICAL)
        self.__webview = webview
        box = Gtk.Box.new(Gtk.Orientation.VERTICAL, 5)
        box.set_margin_start(5)
        box.set_margin_end(5)
        box.set_margin_top(5)
        box.set_margin_bottom(5)
        commands = webview.user_script_commands
        for stored in scripts:
            check = Gtk.CheckButton.new()
            check.set_child(self.__label(stored.script.name))
            check.set_active(stored.enabled)
            check.connect("toggled", self.__on_toggled, stored.id)
            box.append(check)
            error = webview.user_script_error(stored)
            if error:
                label = self.__label(_("Had an error on this page"))
                label.add_css_class("dim-label")
                label.add_css_class("caption")
                label.set_margin_start(28)
                label.set_tooltip_text(clean(error, 200))
                box.append(label)
            for (script_id, command_id, name) in commands:
                if script_id != stored.id:
                    continue
                button = Gtk.Button.new()
                button.set_child(self.__label(name))
                button.add_css_class("flat")
                button.set_margin_start(20)
                button.connect("clicked", self.__on_clicked, command_id)
                box.append(button)
        scrolled = Gtk.ScrolledWindow.new()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_propagate_natural_height(True)
        scrolled.set_propagate_natural_width(True)
        scrolled.set_max_content_height(400)
        scrolled.set_child(box)
        self.append(scrolled)

#######################
# PRIVATE             #
#######################
    @staticmethod
    def __label(text):
        """
            Label for a name chosen by a script
            @param text as str
            @return Gtk.Label
        """
        label = Gtk.Label.new(clean(text))
        label.set_xalign(0)
        label.set_ellipsize(Pango.EllipsizeMode.END)
        label.set_max_width_chars(40)
        return label

    def __on_toggled(self, check, script_id):
        """
            Switch a script on or off, from the next page on
            @param check as Gtk.CheckButton
            @param script_id as str
        """
        App().user_scripts.set_enabled(script_id, check.get_active())

    def __on_clicked(self, button, command_id):
        """
            Run a command
            @param button as Gtk.Button
            @param command_id as str
        """
        button.get_ancestor(Gtk.Popover).popdown()
        self.__webview.run_user_script_command(command_id)
