"""kan CLI runtime entry point.

console-script import-time guard lives in kan/_entry.py. This module keeps the
runtime wiring importable for tests and for Typer command registration.
"""
import sys as _sys

from kan._entry import _write_install_error, is_web_shortcut
from kan.app import app


def cli_main() -> None:
    """CLI 启动钩子与安装错误处理。

    背景: 顶层 try/except (ImportError, ModuleNotFoundError) 兜底 ·
    防安装不完整时抛 60+ 行 traceback · 给用户清晰 reinstall 引导。
    """
    import atexit

    try:
        # Web 和接口发现无需在启动或退出时额外联网检查更新。
        args = _sys.argv[1:]
        if (
            not is_web_shortcut(args)
            and args[0] not in ("web", "ai", "experiment", "program", "follow", "schema", "examples", "help", "-v", "--version")
            and not {"--help", "-h"}.intersection(args)
        ):
            from kan.cli.atexit import _check_updates_atexit
            from kan.storage.stock_names_refresh import maybe_start_stock_names_refresh

            maybe_start_stock_names_refresh()
            atexit.register(_check_updates_atexit)
        try:
            app()
        except Exception as e:
            # 顶层兜底 WatchlistCorruptError · load_watchlist 用 raise 而非 sys.exit ·
            # 由顶层统一转友好提示 · 避免 list / scan / fetch 在损坏场景抛 traceback
            from kan.storage.watchlist import WatchlistCorruptError
            if isinstance(e, WatchlistCorruptError):
                _sys.stderr.write(
                    f"❌ {e}\n"
                    f"   跑 `kan clear --yes` 强制重置(会丢全部自选 · 不可恢复)\n"
                )
                _sys.exit(1)
            raise
    except ImportError as exc:
        _write_install_error(exc)
        _sys.exit(2)
