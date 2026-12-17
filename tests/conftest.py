"""Keep native PyObjC modules loaded across test-only sys.modules patches.

PyObjC extension modules cannot be safely imported a second time after a
mocking context restores sys.modules. Load them before fixtures or tests can
snapshot that dictionary. Windows/Linux do not import Apple frameworks.
"""
import sys

if sys.platform == "darwin":
    import AppKit  # noqa: F401
    import Foundation  # noqa: F401
    import WebKit  # noqa: F401
    import AVFoundation  # noqa: F401
    import EventKit  # noqa: F401
    import Security  # noqa: F401
