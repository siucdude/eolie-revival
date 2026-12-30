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


class SettingsContainer:
    """
        Settings shown in the place of the page. The view is created when
        settings open and disposed of when they close, as the dialog was.
    """

    def __init__(self):
        """
            Init container
        """
        self.__settings_view = None
        self.__deferred = []

    def show_settings(self, category="", key=""):
        """
            Open settings, or switch category when one is named and they
            are already open. Opening them again, with no category, leaves.
            @param category as str
            @param key as str
        """
        if self.__settings_view is not None:
            if category:
                self.__settings_view.show_category(category, key)
                return
            self.leave_settings()
            return
        if self.in_expose:
            self._window.toolbar.actions.view_button.set_active(False)
        from eolie.settings_view import SettingsView
        view = SettingsView(self._window)
        # in_settings before the view is on screen, so a question from the
        # page cannot draw over it while it is being added
        self.__settings_view = view
        if category:
            view.show_category(category, key)
        self.add_settings(view)
        self._window.toolbar.title.entry.show_settings_label(True)

    def leave_settings(self):
        """
            Close settings and show the page that was behind them
        """
        view = self.__settings_view
        if view is None:
            return
        self.__settings_view = None
        self.remove_settings(view)
        view.release()
        view.run_dispose()
        self._window.toolbar.title.entry.show_settings_label(False)
        pending = self.__deferred
        self.__deferred = []
        for callback in pending:
            callback()

    def defer_page_question(self, callback):
        """
            Run callback once settings are closed. A page's dialog waits
            so it does not cover settings. Runs at once when they are closed.
            @param callback as function
            @return bool
        """
        if self.__settings_view is not None:
            self.__deferred.append(callback)
            return True
        callback()
        return False

    @property
    def in_settings(self):
        """
            True while settings are showing
            @return bool
        """
        return self.__settings_view is not None

    @property
    def settings_view(self):
        """
            The open settings, or None
            @return SettingsView
        """
        return self.__settings_view
