"""Finder entry point for the Mac app."""
from contextlib import ExitStack
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import traceback
from threading import Thread

import AppKit as Mac
from Foundation import NSOperationQueue, NSMutableURLRequest, NSObject, NSURL, NSURLRequest
import objc
import WebKit as WK

from desktop.server import exclusive, serve

TITLE = "LookThrough"


def alert(title, message, retry=False):
    panel = Mac.NSAlert.alloc().init()
    panel.setMessageText_(title)
    panel.setInformativeText_(message)
    if retry:
        panel.addButtonWithTitle_("Try Again")
        panel.addButtonWithTitle_("Quit")
    return panel.runModal() == Mac.NSAlertFirstButtonReturn


def menu(app):
    bar = Mac.NSMenu.alloc().init()
    for label, actions in (
        (TITLE, [(f"Quit {TITLE}", "terminate:", "q")]),
        ("File", [("Choose Database", "choose:", "o"),
                  ("Import Database…", "importDatabase:", "i"),
                  ("Choose Additional Backup Folder…", "backupLocation:", ""),
                  ("Show Additional Backup in Finder", "showBackup:", ""),
                  ("Disable Additional Backups", "stopAdditional:", ""),
                  ("Show Data Folder", "showFolder:", ""), ("Print…", "printPage:", "p"),
                  ("Close", "performClose:", "w")]),
        ("Edit", [("Undo", "undo:", "z"), ("Redo", "redo:", "Z"),
                  ("Cut", "cut:", "x"), ("Copy", "copy:", "c"),
                  ("Paste", "paste:", "v"), ("Select All", "selectAll:", "a")]),
        ("View", [("Back", "goBack:", "["), ("Forward", "goForward:", "]"),
                  ("Reload", "reload:", "r")]),
    ):
        item = bar.addItemWithTitle_action_keyEquivalent_(label, None, "")
        submenu = Mac.NSMenu.alloc().initWithTitle_(label)
        item.setSubmenu_(submenu)
        for name, action, key in actions:
            submenu.addItemWithTitle_action_keyEquivalent_(name, action, key)
    app.setMainMenu_(bar)


class Desktop(NSObject):
    """Retain the WebKit delegates and windows until AppKit terminates."""

    @objc.python_method
    def start(self, origin, token):
        self.quitting = False
        self.configuring = False
        self.origin = origin
        self.windows = []
        self.configuration = WK.WKWebViewConfiguration.new()
        self.configuration.setWebsiteDataStore_(WK.WKWebsiteDataStore.nonPersistentDataStore())
        self.configuration.preferences().setTabFocusesLinks_(True)
        self.main = self.new_window(self.configuration)
        launch = NSMutableURLRequest.requestWithURL_(NSURL.URLWithString_(origin + "/_launch"))
        launch.setValue_forHTTPHeaderField_(token, "X-LookThrough")
        self.main.loadRequest_(launch)

    @objc.python_method
    def new_window(self, config):
        area = Mac.NSScreen.mainScreen().visibleFrame().size
        frame = Mac.NSMakeRect(0, 0, min(1320, area.width - 40), min(900, area.height - 64))
        style = (Mac.NSWindowStyleMaskTitled | Mac.NSWindowStyleMaskClosable |
                 Mac.NSWindowStyleMaskMiniaturizable | Mac.NSWindowStyleMaskResizable)
        window = Mac.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            frame, style, Mac.NSBackingStoreBuffered, False)
        window.setReleasedWhenClosed_(False)
        window.setDelegate_(self)
        window.setTitle_(TITLE + (" · Report" if self.windows else " · Mac Beta 1"))
        window.setContentMinSize_(Mac.NSMakeSize(400, 380))
        view = WK.WKWebView.alloc().initWithFrame_configuration_(frame, config)
        view.setNavigationDelegate_(self)
        view.setUIDelegate_(self)
        view.setAllowsBackForwardNavigationGestures_(True)
        window.setContentView_(view)
        if not self.windows:
            accessory = Mac.NSTitlebarAccessoryViewController.alloc().init()
            strip = Mac.NSView.alloc().initWithFrame_(Mac.NSMakeRect(0, 0, 68, 24))
            self.arrows = []
            for index, label in enumerate(("Back", "Forward")):
                button = Mac.NSButton.alloc().initWithFrame_(Mac.NSMakeRect(index * 32, 0, 30, 24))
                button.setTitle_("")
                button.setBordered_(False)
                symbol = "chevron.left" if index == 0 else "chevron.right"
                button.setImage_(Mac.NSImage.imageWithSystemSymbolName_accessibilityDescription_(symbol, label))
                button.setToolTip_(label)
                button.setAccessibilityLabel_(label)
                button.setTarget_(self)
                button.setAction_("navigateHistory:")
                button.setTag_(index)
                button.bind_toObject_withKeyPath_options_("enabled", view, "canGo" + label, None)
                strip.addSubview_(button)
                self.arrows.append(button)
            accessory.setView_(strip)
            accessory.setLayoutAttribute_(Mac.NSLayoutAttributeLeft)
            window.addTitlebarAccessoryViewController_(accessory)
        window.center()
        if not self.windows and "--verify" not in sys.argv:
            window.setFrameAutosaveName_("LookThroughMain")
        self.windows.append(window)
        window.makeKeyAndOrderFront_(None)
        window.makeFirstResponder_(view)
        return view

    def navigateHistory_(self, sender):
        if sender.tag() == 0:
            self.main.goBack()
        else:
            self.main.goForward()

    def choose_(self, sender):
        self.main.window().makeKeyAndOrderFront_(None)
        self.main.loadRequest_(NSURLRequest.requestWithURL_(NSURL.URLWithString_(self.origin + "/")))

    def validateMenuItem_(self, item):
        if item.action() in ("backupLocation:", "stopAdditional:", "showBackup:"):
            return not self.configuring and not self.quitting
        return not self.quitting

    def backupLocation_(self, sender):
        if self.configuring or self.quitting:
            return
        panel = Mac.NSOpenPanel.openPanel()
        panel.setCanChooseFiles_(False)
        panel.setCanChooseDirectories_(True)
        panel.setCanCreateDirectories_(True)
        panel.setPrompt_("Use Folder")
        panel.setMessage_("Keep one additional ZIP per opened database here. "
                          "These files contain financial data and are not encrypted. "
                          "A synced folder may upload them. Choose a private location.")
        if panel.runModal() == Mac.NSModalResponseOK:
            self.configure_backup(Path(panel.URL().path()))

    def stopAdditional_(self, sender):
        self.configure_backup(None)

    @objc.python_method
    def notify_backup(self, title, message):
        alert(title, message)

    @objc.python_method
    def configure_backup(self, destination):
        if self.quitting or self.configuring:
            return
        self.configuring = True
        self.main.window().setSubtitle_("Updating backups…")

        def finished(result):
            self.configuring = False
            if self.quitting:
                return
            self.main.window().setSubtitle_("")
            try:
                success = result.result()
            except Exception:
                if destination is None:
                    self.notify_backup("Could not disable additional copies", "Check data folder permissions.")
                else:
                    self.notify_backup("Could not set backup location", "Choose a writable folder outside the data folder.")
                return
            if not success:
                self.notify_backup("Some copies are pending", "Reopen Settings & backup to check each database.")
            elif destination is None:
                self.notify_backup("Additional copies disabled", "Local backups continue. Existing extra copies are unchanged.")
            else:
                self.notify_backup("Additional backups enabled", "Open Settings & backup to see the folder.")

        future = self.backups.change_location(destination)
        future.add_done_callback(lambda result: NSOperationQueue.mainQueue().addOperationWithBlock_(
            lambda: finished(result)))

    def showBackup_(self, sender):
        try:
            folder = self.backups.destination()
            if not folder:
                alert("Additional backups are off", "Use File → Choose Additional Backup Folder… to enable them.")
                return
            if folder.is_dir() and not folder.is_symlink():
                if Mac.NSWorkspace.sharedWorkspace().openURL_(NSURL.fileURLWithPath_(str(folder))):
                    return
        except OSError:
            pass
        alert("Folder unavailable", "Reconnect the drive or check the folder, then reopen Settings & backup.")

    def showFolder_(self, sender):
        Mac.NSWorkspace.sharedWorkspace().openURL_(NSURL.fileURLWithPath_(str(self.folder)))

    @objc.python_method
    def pick_database(self):
        panel = Mac.NSOpenPanel.openPanel()
        panel.setTitle_("Import a database from a stopped installation or a recovery copy")
        panel.setCanChooseDirectories_(False)
        panel.setResolvesAliases_(False)
        panel.setAllowedFileTypes_(["sqlite3", "sqlite", "db", "zip"])
        if panel.runModal() == Mac.NSModalResponseOK:
            return Path(panel.URL().path())

    @objc.python_method
    def confirm_import(self, source):
        import re
        panel = Mac.NSAlert.alloc().init()
        panel.setMessageText_("Copy this database into LookThrough?")
        panel.setInformativeText_(
            f"{source}\n\nQuit the source app or server first. Keep the original for rollback. "
            "LookThrough verifies both a working copy and a separate recovery copy. "
            "After import, edit only the new working copy.\n\nNew database name without extension")
        field = Mac.NSTextField.alloc().initWithFrame_(Mac.NSMakeRect(0, 0, 320, 26))
        stem = re.sub("[^A-Za-z0-9 _-]", "-", source.stem).lstrip(" _-")[:55] or "Portfolio"
        if (self.folder / (stem + ".sqlite3")).exists():
            stem += " copy"
        field.setStringValue_(stem)
        panel.setAccessoryView_(field)
        panel.window().setInitialFirstResponder_(field)
        panel.addButtonWithTitle_("Import Copy")
        panel.addButtonWithTitle_("Cancel").setKeyEquivalent_("\x1b")
        if panel.runModal() == Mac.NSAlertFirstButtonReturn:
            return str(field.stringValue()).strip()

    @objc.python_method
    def notify_import(self, title, message):
        alert(title, message)

    def importDatabase_(self, sender):
        from desktop.transfer import import_database, DatabaseError
        source = self.pick_database()
        if source is None:
            return
        stem = self.confirm_import(source)
        if stem is None:
            return
        try:
            backup = import_database(source, self.folder, stem)
        except (DatabaseError, OSError, sqlite3.Error) as error:
            message = str(error) if isinstance(error, DatabaseError) else (
                "Check the filename, folder permissions and available disk space, then try again.")
            self.notify_import("Import stopped", message)
            return
        self.choose_(None)
        self.notify_import("Imported " + stem + ".sqlite3",
                           f"Choose the new file to continue. Your original is unchanged. "
                           f"Recovery copy saved in\n{backup}")

    def printPage_(self, sender):
        window = Mac.NSApp.keyWindow() or self.windows[-1]
        if window not in self.windows:
            return
        operation = self.print_operation(window.contentView())
        operation.runOperationModalForWindow_delegate_didRunSelector_contextInfo_(window, None, None, None)

    @objc.python_method
    def print_operation(self, view):
        info = Mac.NSPrintInfo.sharedPrintInfo().copy()
        info.setHorizontalPagination_(Mac.NSFitPagination)
        info.setHorizontallyCentered_(False)
        info.setVerticallyCentered_(False)
        operation = view.printOperationWithPrintInfo_(info)
        # Let WebKit paginate while the main run loop continues to service it.
        operation.setCanSpawnSeparateThread_(True)
        return operation

    def windowWillClose_(self, note):
        window = note.object()
        self.windows.remove(window)
        if window.contentView() == self.main:
            Mac.NSApp.terminate_(None)

    def applicationShouldTerminate_(self, sender):
        if not self.quitting:
            self.quitting = True
            for window in self.windows:
                window.setSubtitle_("Finishing backups…")
                window.setIgnoresMouseEvents_(True)

            def finish():
                # Stop requests, drain snapshots, then release the single-writer lock.
                try:
                    self.resources.close()
                finally:
                    # AppKit runs its modal loop until we reply. Normal queue
                    # callbacks can stay suspended for that entire interval.
                    self.performSelectorOnMainThread_withObject_waitUntilDone_modes_(
                        "finishQuit:", None, False, [Mac.NSModalPanelRunLoopMode, Mac.NSRunLoopCommonModes])

            Thread(target=finish, name="Finish backups").start()
        return Mac.NSTerminateLater

    def finishQuit_(self, sender):
        Mac.NSApp.replyToApplicationShouldTerminate_(True)

    @objc.python_method
    def local(self, url):
        # Compare WebKit's own canonical URL, including the port and authority.
        return url is not None and str(url.absoluteString()).startswith(self.origin + "/")

    def webView_decidePolicyForNavigationAction_decisionHandler_(self, view, action, decide):
        if action.navigationType() == WK.WKNavigationTypeFormResubmitted:
            decide(WK.WKNavigationActionPolicyCancel)
            alert("This page requires a new submission", "Open the form again to review and submit it.")
            return
        decide(WK.WKNavigationActionPolicyAllow if self.local(action.request().URL())
               else WK.WKNavigationActionPolicyCancel)

    def webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_(
            self, view, config, action, features):
        if self.local(action.request().URL()):
            return self.new_window(config)
        return None

    def webView_decidePolicyForNavigationResponse_decisionHandler_(self, view, nav, decide):
        response = nav.response()
        if not self.local(response.URL()):
            decide(WK.WKNavigationResponsePolicyCancel)
        elif str(response.valueForHTTPHeaderField_("Content-Disposition")).lower().startswith("attachment"):
            decide(WK.WKNavigationResponsePolicyDownload)
        else:
            decide(WK.WKNavigationResponsePolicyAllow)

    def webView_navigationResponse_didBecomeDownload_(self, view, nav, download):
        download.setDelegate_(self)

    def download_decideDestinationUsingResponse_suggestedFilename_completionHandler_(
            self, download, response, name, complete):
        complete(self.save_url(name))

    @objc.python_method
    def save_url(self, name):
        panel = Mac.NSSavePanel.savePanel()
        panel.setNameFieldStringValue_(name)
        return panel.URL() if panel.runModal() == Mac.NSModalResponseOK else None

    def download_didFailWithError_resumeData_(self, download, error, data):
        if error.code() != -999:
            alert("Could not save the export", error.localizedDescription())

    def webView_runOpenPanelWithParameters_initiatedByFrame_completionHandler_(
            self, view, params, frame, complete):
        complete(self.open_urls())

    @objc.python_method
    def open_urls(self):
        panel = Mac.NSOpenPanel.openPanel()
        panel.setCanChooseDirectories_(False)
        return panel.URLs() if panel.runModal() == Mac.NSModalResponseOK else None

    def webView_didFailProvisionalNavigation_withError_(self, view, navigation, error):
        # WebKit also signals a cancellation when handing off a download.
        if error.code() not in (-999, 102):
            if alert("Unable to load LookThrough", error.localizedDescription(), retry=True):
                self.choose_(None)
            else:
                Mac.NSApp.terminate_(None)


def main():
    os.umask(0o077)
    app = Mac.NSApplication.sharedApplication()
    app.setActivationPolicy_(Mac.NSApplicationActivationPolicyRegular)
    delegate = Desktop.alloc().init()
    app.setDelegate_(delegate)
    menu(app)
    app.activateIgnoringOtherApps_(True)
    verify = "--verify" in sys.argv
    if verify:
        evidence = Path(tempfile.mkdtemp(prefix="lt-web-e2e-", dir="/tmp")).resolve()
        print(f"Evidence: {evidence}", flush=True)
        folder = evidence / "Preview data"
        from desktop.samples import prepare_samples
        folder.mkdir()
        prepare_samples(folder)
    else:
        folder = Path.home() / "Library" / "Application Support" / TITLE
    while True:
        with ExitStack() as resources:
            delegate.folder = folder
            delegate.resources = resources
            try:
                resources.enter_context(exclusive(folder))
                from desktop.backups import Backups
                from Foundation import NSBundle
                build = NSBundle.mainBundle().objectForInfoDictionaryKey_("CFBundleVersion")
                delegate.backups = Backups(folder, str(build or "source"))
                resources.callback(delegate.backups.close)
                origin, token = resources.enter_context(serve(folder, delegate.backups))
                delegate.start(origin, token)
            except Exception as error:
                if verify:
                    raise
                traceback.print_exc()
                message = ("Another copy of LookThrough is running. Close it before retrying."
                           if isinstance(error, BlockingIOError) else
                           f"Check free space and write access to {folder}, then reopen LookThrough. "
                           f"Existing files are preserved. ({type(error).__name__})")
                if alert("LookThrough could not start", message, retry=True):
                    continue
                return
            if verify:
                from desktop.verify import exercise
                exercise(delegate, evidence)
            app.run()
            return


if __name__ == "__main__":
    main()
