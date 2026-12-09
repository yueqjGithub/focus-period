from queue import Empty, SimpleQueue
import sys
from threading import Thread

from PIL import Image, ImageDraw


def app_icon():
    image = Image.new("RGBA", (128, 128))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((4, 4, 123, 123), radius=29, fill="#326651")
    draw.ellipse((26, 26, 102, 102), outline="#edf8e8", width=8)
    draw.line((64, 45, 64, 64, 77, 72), fill="#edf8e8", width=8, joint="curve")
    return image.resize((64, 64), Image.Resampling.LANCZOS)


class FocusTray:
    def __init__(self, app, image):
        import pystray

        self.app = app
        self.actions = SimpleQueue()
        self.ready = False
        self.icon = pystray.Icon(
            "FocusPeriod", image, "专注时段",
            pystray.Menu(
                pystray.MenuItem(
                    lambda _: "显示倒计时" if app.deadline is not None else "显示专注时段",
                    lambda *_: self.actions.put("show"), default=True,
                ),
                pystray.MenuItem(
                    "退出", lambda *_: self.actions.put("exit"),
                    enabled=lambda _: app.deadline is None,
                ),
            ),
        )
        if sys.platform == "darwin":
            self.icon.run_detached(setup=self.on_ready)
        else:
            Thread(target=self.run, daemon=True).start()
        app.root.after(100, self.process_actions)

    def run(self):
        try:
            self.icon.run(setup=self.on_ready)
        except (OSError, RuntimeError):
            self.actions.put("unavailable")

    def on_ready(self, _icon):
        self.actions.put("ready")

    def process_actions(self):
        try:
            while True:
                action = self.actions.get_nowait()
                if action == "ready":
                    try:
                        self.icon.visible = True
                        self.ready = True
                        self.refresh()
                    except (OSError, RuntimeError):
                        self.actions.put("unavailable")
                elif action == "unavailable":
                    self.ready = False
                    self.app.notice.set("当前桌面无法显示托盘图标。")
                    return
                elif action == "show":
                    self.app.show_window()
                elif action == "exit" and self.app.deadline is None:
                    self.app.root.destroy()
                    return
        except Empty:
            self.app.root.after(100, self.process_actions)

    def refresh(self):
        if self.ready:
            self.icon.update_menu()

    def stop(self):
        self.icon.stop()
