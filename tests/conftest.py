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


import os
from pathlib import Path

import pytest


@pytest.hookimpl(wrapper=True)
def pytest_cmdline_main(config):
    """Supply defaults before xdist parses worker options. Respect explicit -n0."""
    default = "4" if sys.platform == "win32" and os.getenv("GITHUB_ACTIONS") == "true" else "0"
    workers = int(os.getenv("SJTU_TEST_WORKERS", default))
    options = config.option
    if (workers > 1 and not hasattr(config, "workerinput")
            and getattr(options, "numprocesses", 0) is None and options.dist == "no"
            and not options.tx and not options.collectonly and not options.usepdb
            and len(config.args) == 1 and Path(config.args[0]).resolve() == Path(__file__).parent):
        options.numprocesses = min(workers, os.cpu_count() or 2)
        options.dist = "loadfile"
        config.sjtu_parallel = True
    return (yield)


@pytest.hookimpl(optionalhook=True, tryfirst=True)
def pytest_xdist_make_scheduler(config, log):
    if not getattr(config, "sjtu_parallel", False):
        return None
    from xdist.scheduler.loadfile import LoadFileScheduling

    class SuiteScheduler(LoadFileScheduling):
        def _split_scope(self, nodeid):
            # Native hosts, credentials, shared packaging outputs and integration
            # fixtures run on one worker. Keep module fixtures together elsewhere.
            path = super()._split_scope(nodeid)
            if any(word in path for word in (
                "integration", "native", "macos", "windows", "desktop_app",
                "keychain", "credential", "bundle", "release", "packag", "build",
            )):
                return "shared-resources"
            return path

    return SuiteScheduler(config, log)
