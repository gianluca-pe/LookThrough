"""Release and build identity shared by the browser, Mac app and packaging."""

RELEASE = "1.0.0-beta.2"
BUILD = 14  # Increment for each new Mac build, including builds of the same release.

DISPLAY_VERSION = f"{RELEASE} · Build {BUILD}"
MAC_SHORT_VERSION = RELEASE.partition("-")[0]
