"""区分日常帮助和从实际注册命令生成的自动化目录。"""

from __future__ import annotations

import json
from enum import StrEnum
from typing import Annotated

import typer
from click import Command, Context, Group
from typer.core import TyperCommand

from kan import __version__
from kan.app import app
from kan.help_text import print_root_help


@app.command(name="help")
def help_cmd() -> None:
    """查看日常用法。"""
    print_root_help()


class CatalogFormat(StrEnum):
    terminal = "terminal"
    json = "json"


def _commands(group: Command) -> dict[str, Command]:
    if not isinstance(group, Group):
        return {}
    return {name: cmd for name, cmd in sorted(group.commands.items()) if not cmd.hidden}


def _catalog(group: Command, prefix: str = "") -> list[dict[str, object]]:
    rows = []
    for name, command in _commands(group).items():
        path = prefix + name
        rows.append({
            "name": path,
            "description": command.get_short_help_str(limit=80),
            "json_option": any(
                "--format" in param.opts and "json" in getattr(param.type, "choices", ())
                for param in command.params
            ),
        })
        rows.extend(_catalog(command, path + " "))
    return rows


class CatalogCommand(TyperCommand):
    def get_help(self, ctx: Context) -> str:
        lines = [
            "慢慢看 · AI 与脚本命令目录",
            "",
            "  kan ai --format json                     读取研究入口与最小示例",
            "  kan ai --commands --format json          读取本机全部命令",
            "  kan schema --section metrics --format json  日线指标、单位与窗口",
            "  kan follow result.json --windows 1,5,20  核对原名单之后的表现",
            "  kan program --examples                   条件贡献、走势对比、因子验证与相似案例",
            "  kan cohorts --schema                     多批原始名单与独立分组对照",
            "  kan dossier --help                       多季财务与事件时间线",
            "  kan schema --section find --format json  查询筛选字段与参数",
            "  kan examples --format json               获取完整示例",
            "  kan mcp install --dry-run                预览本机 MCP 注册",
            "",
            "直接执行下列命令，加 --help 核对参数。示例：kan trend --help",
            "",
        ]
        for name, command in _commands(ctx.find_root().command).items():
            children = " / ".join(_commands(command))
            detail = children or command.get_short_help_str(limit=58)
            lines.append(f"  kan {name:<12} {detail}")
        return "\n".join(lines)


@app.command(cls=CatalogCommand)
def ai(
    ctx: typer.Context,
    fmt: Annotated[CatalogFormat, typer.Option("--format")] = CatalogFormat.terminal,
    commands: Annotated[bool, typer.Option("--commands", help="列出所有实际注册的命令及 JSON 支持")] = False,
) -> None:
    """查看研究任务、最小示例和本机命令。"""
    if fmt is CatalogFormat.json:
        from kan.service.program_views import research_guide

        payload: dict[str, object] = {"command": "ai", "package_version": __version__}
        if commands:
            payload["commands"] = _catalog(ctx.find_root().command)
        else:
            payload.update(research_guide(mcp=False))
        typer.echo(json.dumps(payload, ensure_ascii=False))
    else:
        typer.echo(ctx.get_help())
