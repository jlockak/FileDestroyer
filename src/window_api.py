"""
Module providing a Python-to-JavaScript bridge for native window management.

When the application is run in a PyWebView native window, the `WindowAPI` class
is injected directly into the JavaScript context. This allows the frontend React/JS
code to call these Python methods as asynchronous functions to control the native
OS window (minimize, maximize, close) since we are using a custom frameless titlebar.
"""
# pylint: disable=import-error

import webview


class WindowAPI:
    """
    Exposes native window controls to the frontend JavaScript environment.

    In the frontend, these methods can be called via `window.pywebview.api.method_name()`.

    Attributes:
        _is_maximized (bool): Internal state tracking whether the window is currently maximized.
    """

    def __init__(self):
        """Initializes the window API state."""
        self._is_maximized = False

    def minimize(self):
        """
        Minimizes the native OS window to the taskbar.
        """
        if webview.windows:
            webview.windows[0].minimize()

    def toggle_maximize(self):
        """
        Toggles the native OS window between maximized (fullscreen) and restored (windowed) states.
        """
        if webview.windows:
            if self._is_maximized:
                webview.windows[0].restore()
                self._is_maximized = False
            else:
                webview.windows[0].maximize()
                self._is_maximized = True

    def close(self):
        """
        Destroys the native OS window, which subsequently triggers the shutdown
        of the background HTTP server and gracefully exits the application.
        """
        if webview.windows:
            webview.windows[0].destroy()
