import webview

class WindowAPI:
    def __init__(self):
        self._is_maximized = False

    def minimize(self):
        if webview.windows:
            webview.windows[0].minimize()

    def toggle_maximize(self):
        if webview.windows:
            if self._is_maximized:
                webview.windows[0].restore()
                self._is_maximized = False
            else:
                webview.windows[0].maximize()
                self._is_maximized = True

    def close(self):
        if webview.windows:
            webview.windows[0].destroy()