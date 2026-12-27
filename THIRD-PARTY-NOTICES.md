# Third-party notices

The following libraries are bundled in app/static/js/vendor/chart.umd.min.js.
Their original headers remain intact; upstream license texts are included here.

| Component | Version | License and upstream source |
| --- | --- | --- |
| Chart.js | 4.5.0 | MIT; [license](licenses/Chart.js-LICENSE.txt), [upstream](https://github.com/chartjs/Chart.js/tree/v4.5.0) |
| @kurkle/color | 0.3.2 | MIT; [license](licenses/kurkle-color-LICENSE.txt), [upstream](https://github.com/kurkle/color/tree/v0.3.2) |

The bundled headers identify 2025 Chart.js Contributors and 2023 Jukka Kurkela;
the license files are retained verbatim from the corresponding upstream tags.

Source environments install Python dependencies with pip. See
[verified versions](requirements-verified.txt) and [Mac build dependencies](desktop/requirements.txt).
The local Mac build uses PyInstaller to bundle Python, PyObjC and application
dependencies. AppKit and WebKit come from macOS. Review the bundled runtime
and dependency notices before distributing a Mac build.

Model references and assumptions are documented in CURRENT-BEHAVIOR.md and in the
application. Linked external reports and the public FX provider's content are not
bundled here. LookThrough itself uses the [BSD 3-Clause License](LICENSE). The
JavaScript libraries retain their own MIT licenses and copyright notices above.
