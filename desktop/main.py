"""Finder entry point for the synthetic Mac preview."""
from contextlib import ExitStack
import os
from pathlib import Path
import sys
import tempfile
import traceback

import AppKit as Mac
from Foundation import NSObject, NSURL, NSURLRequest
import objc
import WebKit as WK

from desktop.server import exclusive, serve

TITLE = "LookThrough Web Preview"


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
        ("File", [("Choose Database", "choose:", "o"), ("Print…", "printPage:", "p"),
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


class Preview(NSObject):
    """Retain the WebKit delegates and windows until AppKit terminates."""

    @objc.python_method
    def start(self, origin):
        self.origin = origin
        self.windows = []
        self.configuration = WK.WKWebViewConfiguration.new()
        self.configuration.setWebsiteDataStore_(WK.WKWebsiteDataStore.nonPersistentDataStore())
        self.configuration.preferences().setTabFocusesLinks_(True)
        self.main = self.new_window(self.configuration)
        self.choose_(None)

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
        window.setTitle_(TITLE + (" · Report" if self.windows else " · Synthetic data"))
        window.setContentMinSize_(Mac.NSMakeSize(400, 380))
        view = WK.WKWebView.alloc().initWithFrame_configuration_(frame, config)
        view.setNavigationDelegate_(self)
        view.setUIDelegate_(self)
        view.setAllowsBackForwardNavigationGestures_(True)
        window.setContentView_(view)
        window.center()
        self.windows.append(window)
        window.makeKeyAndOrderFront_(None)
        window.makeFirstResponder_(view)
        return view

    def choose_(self, sender):
        self.main.window().makeKeyAndOrderFront_(None)
        self.main.loadRequest_(NSURLRequest.requestWithURL_(NSURL.URLWithString_(self.origin + "/")))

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

    def applicationWillTerminate_(self, notification):
        self.resources.close()

    @objc.python_method
    def local(self, url):
        # Compare WebKit's own canonical URL, including the port and authority.
        return url is not None and str(url.absoluteString()).startswith(self.origin + "/")

    def webView_decidePolicyForNavigationAction_decisionHandler_(self, view, action, decide):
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
    delegate = Preview.alloc().init()
    app.setDelegate_(delegate)
    menu(app)
    app.activateIgnoringOtherApps_(True)
    verify = "--verify" in sys.argv
    if verify:
        evidence = Path(tempfile.mkdtemp(prefix="lt-web-e2e-", dir="/tmp")).resolve()
        print(f"Evidence: {evidence}", flush=True)
        folder = evidence / "Preview data"
    else:
        folder = Path.home() / "Library" / "Application Support" / TITLE
    while True:
        with ExitStack() as resources:
            delegate.resources = resources
            try:
                resources.enter_context(exclusive(folder))
                origin = resources.enter_context(serve(folder))
                delegate.start(origin)
            except Exception as error:
                if verify:
                    raise
                traceback.print_exc()
                message = ("Another preview is running. Close it before retrying."
                           if isinstance(error, BlockingIOError) else
                           f"Check free space and write access to {folder}, then reopen the preview. "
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
