"""Release and build identity shared by the browser, Mac app and packaging."""

RELEASE = "2027.01.01-rc.1"
BUILD = 17  # Increment for each new Mac build, including builds of the same release.

DISPLAY_VERSION = f"{RELEASE} · Build {BUILD}"
MAC_SHORT_VERSION = RELEASE.partition("-")[0]
