from __future__ import annotations

import unittest

from sjtu_learning_assistant.windows_startup_error import windows_backend_startup_message


class WebView2RuntimeNotFoundException(RuntimeError):
    pass


class BadImageFormatException(RuntimeError):
    pass


class WindowsStartupErrorTests(unittest.TestCase):
    def test_explicit_runtime_absence_has_runtime_repair(self):
        for error in (
            WebView2RuntimeNotFoundException("runtime unavailable"),
            RuntimeError("WebView2 Runtime is not installed"),
            RuntimeError("Couldn't find a compatible WebView2 Runtime installation to host WebViews."),
        ):
            with self.subTest(error=type(error).__name__):
                message = windows_backend_startup_message(error)
                self.assertIn("未找到可用的 Microsoft Edge WebView2 Runtime", message)
                self.assertIn("微软官方", message)

    def test_pythonnet_module_and_runtime_assembly_have_component_repair(self):
        for error in (
            ModuleNotFoundError("missing module", name="clr"),
            ModuleNotFoundError("missing module", name="pythonnet"),
            ModuleNotFoundError("missing module", name="clr_loader"),
            ImportError("Unable to load Python.Runtime.dll"),
            RuntimeError("You must have pythonnet installed in order to use pywebview."),
        ):
            with self.subTest(error=type(error).__name__):
                message = windows_backend_startup_message(error)
                self.assertIn("pythonnet/CLR 界面组件无法加载", message)
                self.assertIn("完整重新安装本应用", message)
                self.assertNotIn("修复微软官方 WebView2 Runtime", message)

    def test_clr_initialization_has_framework_repair(self):
        message = windows_backend_startup_message(
            RuntimeError("Failed to create a default .NET runtime, which would have been netfx")
        )
        self.assertIn(".NET Framework 运行时无法初始化", message)
        self.assertIn("修复 .NET Framework 4.8", message)

    def test_loader_and_assemblies_have_package_repair(self):
        for component in (
            "WebView2Loader.dll", "Microsoft.Web.WebView2.Core.dll",
            "Microsoft.Web.WebView2.WinForms.dll",
        ):
            with self.subTest(component=component):
                message = windows_backend_startup_message(OSError("Cannot load " + component))
                self.assertIn("安装包中的 WebView2 界面组件无法加载", message)
                self.assertIn("完整解压 Windows x64", message)
                self.assertNotIn("修复微软官方 WebView2 Runtime", message)

    def test_bad_image_or_winerror_193_has_architecture_repair(self):
        native_error = OSError("invalid native binary")
        native_error.winerror = 193
        for error in (BadImageFormatException("invalid binary"), native_error):
            with self.subTest(error=type(error).__name__):
                message = windows_backend_startup_message(error)
                self.assertIn("架构不兼容", message)
                self.assertIn("Windows x64", message)

    def test_visual_cpp_missing_has_matching_repair(self):
        for component in ("VCRUNTIME140.dll", "VCRUNTIME140_1.dll", "MSVCP140.dll"):
            with self.subTest(component=component):
                message = windows_backend_startup_message(OSError("Cannot load " + component))
                self.assertIn("缺少 Visual C++ 运行库", message)
                self.assertIn("运行库（x64）", message)

    def test_nested_cause_and_context_preserve_specific_diagnosis(self):
        for relation in ("__cause__", "__context__"):
            with self.subTest(relation=relation):
                outer = RuntimeError("backend failed")
                setattr(outer, relation, ModuleNotFoundError("missing", name="pythonnet"))
                self.assertIn("pythonnet/CLR", windows_backend_startup_message(outer))

    def test_ambiguous_native_missing_file_is_not_labeled_runtime_absence(self):
        error = OSError("The specified module could not be found")
        error.winerror = 126
        message = windows_backend_startup_message(error)
        self.assertIn("Windows 界面启动失败", message)
        self.assertIn("本机诊断日志", message)
        self.assertNotIn("未找到可用的 Microsoft", message)

    def test_unknown_failure_does_not_guess_runtime_and_has_local_diagnostics(self):
        message = windows_backend_startup_message(RuntimeError("unknown backend problem"))
        self.assertIn("logs/desktop.log", message)
        self.assertIn("%LOCALAPPDATA%", message)
        self.assertIn("SJTU_APP_SUPPORT_DIR", message)
        self.assertNotIn("WebView2 Runtime", message)

    def test_all_categories_discard_original_sensitive_text(self):
        sensitive = " C:\\Users\\fixture-user\\private /Users/fixture-user/private Bearer fixture-secret password=fixture-password"
        for marker in (
            "unknown", "WebView2 Runtime is not installed", "Python.Runtime.dll",
            "WebView2Loader.dll", "VCRUNTIME140.dll", "Failed to create a default .NET runtime",
        ):
            with self.subTest(marker=marker):
                message = windows_backend_startup_message(RuntimeError(marker + sensitive))
                self.assertNotIn("fixture-user", message)
                self.assertNotIn("fixture-secret", message)
                self.assertNotIn("fixture-password", message)
                self.assertNotIn("Bearer", message)

    def test_circular_exception_chain_is_bounded(self):
        outer = RuntimeError("unknown")
        inner = ModuleNotFoundError("missing", name="clr")
        outer.__cause__ = inner
        inner.__cause__ = outer
        self.assertIn("pythonnet/CLR", windows_backend_startup_message(outer))

    def test_exception_with_unusable_string_still_reports(self):
        class BrokenStringError(RuntimeError):
            def __str__(self):
                raise ValueError("unprintable")

        self.assertIn("Windows 界面启动失败", windows_backend_startup_message(BrokenStringError()))


if __name__ == "__main__":
    unittest.main()
