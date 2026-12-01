"""Windows notification area and macOS menu bar integrations."""
import logging
import subprocess
import threading
from functools import partial

log = logging.getLogger("inventory.desktop")


class WindowsTray:
    def __init__(self, image_path, entries, dispatch):
        import pystray
        from PIL import Image
        from pystray._util import win32

        class Icon(pystray.Icon):
            def _on_notify(self, wparam, lparam):
                # pystray caches its Windows menu. Refresh on the tray thread just before opening it.
                if lparam == win32.WM_RBUTTONUP:
                    self.update_menu()
                super()._on_notify(wparam, lparam)

        def activate(action, _icon, _item):
            dispatch(action)

        def menu_items():
            for label, action, enabled, checked in entries():
                yield pystray.MenuItem(
                    label, partial(activate, action),
                    enabled=enabled, checked=(None if checked is None else lambda _item, value=checked: value),
                    default=action == "show",
                )

        with Image.open(image_path) as source:
            image = source.convert("RGBA")
        self.icon = Icon("HomeInventory", image, "Home Inventory", pystray.Menu(menu_items))
        ready = threading.Event()

        def setup(icon):
            try:
                icon.visible = True
            finally:
                ready.set()

        self.icon.run_detached(setup=setup)
        ready.wait(5)
        if not self.icon.visible:
            self.icon.stop()
            raise RuntimeError("Could not show the Home Inventory tray icon")

    def notify(self, message):
        self.icon.notify(message, "Home Inventory")

    def stop(self):
        self.icon.stop()


def mac_tray(image_path, entries, dispatch, background):
    """Use AppKit on pywebview's main loop, including Finder reopening an existing bundle."""
    import AppKit
    import objc
    from webview.platforms.cocoa import BrowserView

    class HomeInventoryAppDelegate(BrowserView.AppDelegate):
        def applicationShouldHandleReopen_hasVisibleWindows_(self, app, has_visible_windows):
            dispatch("show")
            return False

        def applicationShouldTerminate_(self, app):
            dispatch("terminate")
            return AppKit.NSTerminateLater

    class HomeInventoryTrayDelegate(AppKit.NSObject):
        def menuNeedsUpdate_(self, menu):
            menu.removeAllItems()
            for label, action, enabled, checked in entries():
                item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                    label, "performTrayAction:", "")
                item.setTarget_(self)
                item.setRepresentedObject_(action)
                item.setEnabled_(enabled)
                if checked is not None:
                    item.setState_(int(checked))
                menu.addItem_(item)

        @objc.IBAction
        def performTrayAction_(self, sender):
            dispatch(sender.representedObject())

    class MacTray:
        def __init__(self):
            app = AppKit.NSApplication.sharedApplication()
            BrowserView.AppDelegate = HomeInventoryAppDelegate
            if background:
                app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)
            self.delegate = HomeInventoryTrayDelegate.alloc().init()
            self.bar = AppKit.NSStatusBar.systemStatusBar()
            self.item = self.bar.statusItemWithLength_(AppKit.NSVariableStatusItemLength)
            image = AppKit.NSImage.alloc().initWithContentsOfFile_(str(image_path))
            image.setSize_((18, 18))
            self.item.button().setImage_(image)
            self.item.button().setToolTip_("Home Inventory")
            menu = AppKit.NSMenu.alloc().init()
            menu.setAutoenablesItems_(False)
            menu.setDelegate_(self.delegate)
            self.item.setMenu_(menu)

        def notify(self, message):
            script = ('on run argv\n display notification (item 1 of argv) with title "Home Inventory"'
                      '\nend run')
            subprocess.Popen(["/usr/bin/osascript", "-e", script, message], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)

        def stop(self):
            self.bar.removeStatusItem_(self.item)

    return MacTray()


def mac_visibility(visible):
    import AppKit
    from PyObjCTools import AppHelper

    app = AppKit.NSApplication.sharedApplication()
    policy = (AppKit.NSApplicationActivationPolicyRegular if visible
              else AppKit.NSApplicationActivationPolicyAccessory)
    AppHelper.callAfter(app.setActivationPolicy_, policy)


def mac_terminate():
    import AppKit
    from PyObjCTools import AppHelper

    app = AppKit.NSApplication.sharedApplication()
    AppHelper.callAfter(app.replyToApplicationShouldTerminate_, True)
