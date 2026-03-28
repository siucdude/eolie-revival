# Copyright (c) 2017-2021 Cedric Bellegarde <cedric.bellegarde@adishatz.org>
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

import gi
gi.require_version('Graphene', '1.0')
from gi.repository import Gtk, Gdk, Graphene

from math import pi


class LabelIndicator(Gtk.Label):
    """
        Label with an indicator
    """

    def __init__(self, is_count):
        """
            Init label
            @param count as bool
        """
        Gtk.Label.__init__(self)
        self.set_size_request(8, 5)
        if is_count:
            self.__margin = 0
            self.get_style_context().add_class("text-x-small")
        else:
            self.__margin = 10
        self.set_xalign(0.0)
        self.set_yalign(1)
        self.__count = 0
        self.__unshown = []

    def add(self):
        """
            Add to count
        """
        self.__count += 1
        self.__update_count()

    def remove(self):
        """
            Remove from count
        """
        self.__count -= 1
        self.__update_count()

    def mark(self, webview):
        """
            Mark view as show or unshown
            @param webview as WebView
        """
        if webview.shown and webview in self.__unshown:
            self.__unshown.remove(webview)
        elif not webview.shown and webview not in self.__unshown:
            self.__unshown.append(webview)
        self.queue_draw()

    def do_measure(self, orientation, for_size):
        """
            Add circle width
        """
        (min_size, nat_size, min_baseline, nat_baseline) = \
            Gtk.Label.do_measure(self, orientation, for_size)
        if orientation == Gtk.Orientation.HORIZONTAL:
            # Return -1 for baselines in horizontal orientation (not meaningful)
            return (max(0, min_size + self.__margin),
                    max(0, nat_size + self.__margin),
                    -1, -1)
        return (min_size, nat_size, min_baseline, nat_baseline)

    def do_snapshot(self, snapshot):
        """
            Draw indicator and label
            @param snapshot as Gtk.Snapshot
        """
        Gtk.Label.do_snapshot(self, snapshot)
        if self.__unshown:
            w = self.get_width()
            rect = Graphene.Rect().init(0, 0, w, self.get_height())
            cr = snapshot.append_cairo(rect)
            cr.stroke()
            cr.translate(w - 4, 3)
            cr.set_line_width(1)
            rgba = Gdk.RGBA()
            rgba.parse("red")
            cr.set_source_rgba(rgba.red, rgba.green, rgba.blue, rgba.alpha)
            cr.arc(0, 0, 2, 0, 2 * pi)
            cr.stroke_preserve()
            cr.set_source_rgba(rgba.red, rgba.green, rgba.blue, rgba.alpha)
            cr.fill()

#######################
# PRIVATE             #
#######################
    def __update_count(self):
        """
            Update view count
        """
        count = max(1, self.__count)
        if count == 1:
            self.set_text(" ")
        else:
            self.set_text(str(count))
