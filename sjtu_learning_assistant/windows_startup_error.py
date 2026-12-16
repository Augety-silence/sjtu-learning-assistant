"""为 Windows 界面启动异常提供固定、无敏感内容的修复提示。"""
from __future__ import annotations


_DIAGNOSTIC_HINT = (
    "诊断入口：本机应用数据目录中的 logs/desktop.log。"
    "默认目录为 %LOCALAPPDATA%\\SJTU Learning Assistant；"
    "如设置了 SJTU_APP_SUPPORT_DIR，请查看该目录。"
)


def windows_backend_startup_message(error: BaseException) -> str:
    """只用明确的组件标识分类，不把原始异常或路径拼入界面。"""
    details = []
    missing_modules = set()
    architecture_error = False
    current = error
    seen = set()
    for _ in range(4):
        if not isinstance(current, BaseException) or id(current) in seen:
            break
        seen.add(id(current))
        try:
            detail = str(current)[:8192].casefold()
        except Exception:
            detail = ""
        details.append(type(current).__name__.casefold() + " " + detail)
        if isinstance(current, ModuleNotFoundError):
            missing_modules.add(current.name)
        architecture_error = architecture_error or getattr(current, "winerror", None) == 193
        current = current.__cause__ or current.__context__
    text = " ".join(details)

    if architecture_error or "badimageformatexception" in text:
        reason = (
            "界面组件的架构不兼容。请使用 Windows x64 发行包完整重新安装，"
            "并确认所安装的运行库也是 x64 版本。"
        )
    elif any(name in text for name in ("vcruntime140", "msvcp140")):
        reason = (
            "缺少 Visual C++ 运行库。请安装或修复微软 Visual C++ v14 "
            "运行库（x64），然后重试。"
        )
    elif any(name in text for name in (
        "webview2loader.dll", "microsoft.web.webview2.core.dll",
        "microsoft.web.webview2.winforms.dll",
    )):
        reason = (
            "安装包中的 WebView2 界面组件无法加载。请完整解压 Windows x64 发行包"
            "或重新安装本应用，避免只复制 EXE。"
        )
    elif any(name in text for name in (
        "webview2runtimenotfoundexception", "webview2 runtime is not installed",
        "webview2 runtime not installed", "webview2 runtime is missing",
        "compatible webview2 runtime installation",
    )):
        reason = (
            "未找到可用的 Microsoft Edge WebView2 Runtime。"
            "请安装或修复微软官方 WebView2 Runtime 后重试。"
        )
    elif any(name in text for name in (
        "failed to create a default .net runtime", "failed to create a .net runtime",
        "failed to initialize .net", "could not find a .net runtime",
    )):
        reason = (
            "Windows 的 .NET Framework 运行时无法初始化。"
            "请启用或修复 .NET Framework 4.8 后重试。"
        )
    elif missing_modules.intersection(("clr", "pythonnet", "clr_loader")) or any(
        name in text for name in (
            "python.runtime.dll", "pythonnet cannot be loaded", "pythonnet installed",
        )
    ):
        reason = (
            "pythonnet/CLR 界面组件无法加载。请完整重新安装本应用；"
            "若 .NET Framework 尚未启用，请启用或修复 .NET Framework 4.8 后重试。"
        )
    else:
        reason = "请查看本机诊断日志以确认原因。"
    return "Windows 界面启动失败：" + reason + " " + _DIAGNOSTIC_HINT
