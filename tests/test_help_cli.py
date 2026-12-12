"""日常命令、网页直达与 AI 目录的入口契约。"""

from __future__ import annotations

import builtins
import json
import re
import sys

import pytest
from typer.testing import CliRunner

from kan.cli import app

ANSI_PATTERN = re.compile(r"\x1b\[[0-9;]*m")


def strip_ansi(text: str) -> str:
    return ANSI_PATTERN.sub("", text)


@pytest.mark.parametrize(
    "args,code,open_browser,port",
    [
        ([], None, True, 8876),
        (["600519"], "600519", True, 8876),
        (["--no-open", "--port", "8877"], None, False, 8877),
        (["000001", "--no-open", "--port", "8878"], "000001", False, 8878),
        (["--port=8879", "000001"], "000001", True, 8879),
        (["web", "600519", "--no-open"], "600519", False, 8876),
    ],
)
def test_open_web(args, code, open_browser, port, monkeypatch):
    calls = []
    monkeypatch.setattr("kan.web.server.run_server", lambda **kwargs: calls.append(kwargs))
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    assert calls == [{"code": code, "open_browser": open_browser, "port": port}]


@pytest.mark.parametrize("args", [["123"], ["１２３４５６"], ["web", "a/b"], ["--port", "0"]])
def test_invalid_input_does_not_open_browser(args, monkeypatch):
    monkeypatch.setattr("kan.web.server.run_server", lambda **_: pytest.fail("unexpected launch"))
    assert CliRunner().invoke(app, args).exit_code == 2


@pytest.mark.parametrize("args", [["--help"], ["-h"], ["help"]])
def test_root_help_stays_short(args):
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0
    assert "kan 600519" in result.stdout
    assert "kan ai" in result.stdout
    assert "kan add" in result.stdout
    assert "kan trend" not in result.stdout
    assert "--format" not in result.stdout


def test_console_script_root_help_bypasses_full_cli_import(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """kan --help 走 entrypoint fast path,避免加载全部命令注册图。"""
    from kan import _entry

    real_import = builtins.__import__

    def guarded_import(name: str, *args, **kwargs):
        if name == "kan.cli" or name.startswith("kan.cli."):
            raise AssertionError("root help fast path imported full CLI")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(sys, "argv", ["kan", "--help"])
    monkeypatch.delenv("_KAN_COMPLETE", raising=False)
    monkeypatch.delenv("_TYPER_COMPLETE_ARGS", raising=False)
    monkeypatch.setattr(_entry, "_maybe_print_boot_banner", lambda: None)
    monkeypatch.setattr(_entry, "_print_fast_help", lambda: print("FAST_HELP"))
    monkeypatch.setattr(builtins, "__import__", guarded_import)

    _entry.main()

    assert capsys.readouterr().out.strip() == "FAST_HELP"


@pytest.mark.parametrize("args", [[], ["600519"], ["web"], ["--no-open"]])
def test_console_web_startup_skips_background_updates(monkeypatch, args):
    from kan import _entry

    calls = []
    monkeypatch.setattr(sys, "argv", ["kan", *args])
    monkeypatch.delenv("_KAN_COMPLETE", raising=False)
    monkeypatch.delenv("_TYPER_COMPLETE_ARGS", raising=False)
    monkeypatch.setattr("kan.web.server.run_server", lambda **kwargs: calls.append(kwargs))
    monkeypatch.setattr("kan.storage.stock_names_refresh.maybe_start_stock_names_refresh",
                        lambda: pytest.fail("unexpected refresh"))
    monkeypatch.setattr("kan.cli.atexit._check_updates_atexit", lambda: None)
    with pytest.raises(SystemExit) as stopped:
        _entry.main()
    assert stopped.value.code == 0
    assert len(calls) == 1


def test_console_script_root_help_skips_completion_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """completion 子调用必须交回 Typer,不能被 fast help 污染输出。"""
    from kan import _entry

    monkeypatch.setenv("_KAN_COMPLETE", "complete_zsh")

    assert not _entry._should_print_fast_help(["kan", "--help"])


def test_find_help_can_register_only_its_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """find help 不应为一个帮助页加载完整 CLI 注册图。"""
    from kan import _entry

    monkeypatch.delenv("_KAN_COMPLETE", raising=False)
    monkeypatch.delenv("_TYPER_COMPLETE_ARGS", raising=False)

    assert _entry._fast_subcommand_help_command(["kan", "find", "--help"]) == "find"
    assert _entry._fast_subcommand_help_command(["kan", "find", "-h"]) == "find"
    assert _entry._fast_subcommand_help_command(["kan", "scan", "--help"]) is None
    assert _entry._fast_subcommand_help_command([]) is None


def test_find_help_fast_registration_skips_completion_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """shell completion 仍需完整命令图，不能走单命令帮助路径。"""
    from kan import _entry

    monkeypatch.setenv("_KAN_COMPLETE", "complete_zsh")

    assert _entry._fast_subcommand_help_command(["kan", "find", "--help"]) is None


def test_ai_directory_lists_registered_commands_and_json_support():
    runner = CliRunner()
    catalog = runner.invoke(app, ["ai", "--commands", "--format", "json"])
    assert catalog.exit_code == 0, catalog.output
    payload = json.loads(catalog.stdout)
    assert payload["command"] == "ai"
    commands = {row["name"]: row for row in payload["commands"]}
    assert commands["discover"]["json_option"]
    assert commands["experiment"]["json_option"]
    assert commands["observe save"]["json_option"]
    assert commands["study run"]["json_option"]
    assert commands["mcp install"]["json_option"]
    assert not commands["web"]["json_option"]
    assert not commands["study schema"]["json_option"]
    for args in (["ai"], ["ai", "--help"]):
        result = runner.invoke(app, args)
        assert result.exit_code == 0
        assert "kan trend --help" in result.stdout
        assert "kan ai --format json" in result.stdout
        assert "kan observe " in result.stdout


def test_subcommand_help_unaffected() -> None:
    """子命令 --help 仍走 typer 默认"""
    runner = CliRunner()
    result = runner.invoke(app, ["scan", "--help"])
    assert result.exit_code == 0
    # typer 默认 help 标志：Usage: 行 + Options 段
    assert "Usage:" in result.stdout
    assert "Options" in result.stdout


def test_low_high_help_points_to_find_pos_shortcut() -> None:
    runner = CliRunner()
    for command in ("low", "high"):
        result = runner.invoke(app, [command, "--help"])
        assert result.exit_code == 0
        assert "find --pos" in strip_ansi(result.stdout)


# --- _maybe_print_boot_banner 测试 (背景 · 补 CR finding)
#
# 历史背景在 kan/cli.py:14-32 加了 stderr boot banner 但零测试覆盖 ·
# 违反「新功能必须同步写测试」· 补齐 4 case 参数化测试


@pytest.mark.parametrize(
    "command, extra_args, env_no_banner, isatty, should_write",
    [
        # case 1: 白名单内 + TTY + 无 --help → 应写
        ("scan", [], False, True, True),
        # case 2: 白名单外 + TTY → 不写 (e.g. kan update)
        ("update", [], False, True, False),
        # case 3: 白名单内 + --help → 不写 (帮助文档已经清晰)
        ("scan", ["--help"], False, True, False),
        # case 4: KAN_NO_BOOT_BANNER=1 env → 不写
        ("scan", [], True, True, False),
        # case 5: theme 子命令组 + TTY → 应写 (补 · 防 banner 漏 theme 子命令组的 cold-start 黑屏回归)
        ("theme", [], False, True, True),
        # case 6: board 子命令组 + TTY → 应写
        ("board", [], False, True, True),
    ],
    ids=[
        "whitelist+tty",
        "non-whitelist",
        "with-help",
        "env-suppressed",
        "theme-whitelisted",
        "board-whitelisted",
    ],
)
def test_maybe_print_boot_banner(
    command: str,
    extra_args: list[str],
    env_no_banner: bool,
    isatty: bool,
    should_write: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_maybe_print_boot_banner 4 case 参数化测试 (历史背景)。

    覆盖：白名单 / --help 排除 / KAN_NO_BOOT_BANNER env / TTY 判断 所有分支。
    """
    import io

    from kan._entry import _maybe_print_boot_banner

    # 构造 sys.argv
    argv = ["kan", command, *extra_args]
    monkeypatch.setattr(sys, "argv", argv)

    # 构造 stderr (StringIO + isatty 通过 setattr 模拟)
    buf = io.StringIO()
    buf.isatty = lambda: isatty  # type: ignore[assignment]
    monkeypatch.setattr(sys, "stderr", buf)

    # KAN_NO_BOOT_BANNER env
    if env_no_banner:
        monkeypatch.setenv("KAN_NO_BOOT_BANNER", "1")
    else:
        monkeypatch.delenv("KAN_NO_BOOT_BANNER", raising=False)

    _maybe_print_boot_banner()

    output = buf.getvalue()
    if should_write:
        assert "启动中" in output, (
            f"expected banner in stderr · case: {command} {extra_args}"
        )
    else:
        assert "启动中" not in output, (
            f"unexpected banner · case: {command} {extra_args} · got: {output!r}"
        )
