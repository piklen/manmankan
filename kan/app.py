"""所有 CLI 命令共用的 Typer 根入口。"""

from typing import Annotated

import typer
from click import Context
from typer.core import TyperGroup

from kan import __version__
from kan._entry import is_web_shortcut
from kan.help_text import root_help_text


class KanGroup(TyperGroup):
    def parse_args(self, ctx: Context, args: list[str]) -> list[str]:
        # 无参数、代码和启动选项复用同一个 web 命令。补全只解析，不启动应用。
        if not ctx.resilient_parsing and is_web_shortcut(args):
            args = ["web", *args]
        return super().parse_args(ctx, args)

    def get_help(self, ctx: Context) -> str:
        return root_help_text()


app = typer.Typer(
    name="kan",
    cls=KanGroup,
    help="慢慢看 · 本机 A 股研究",
    context_settings={"help_option_names": ["-h", "--help"]},
)


def version_callback(value: bool) -> None:
    if value:
        typer.echo(f"kan {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool | None,
        typer.Option("--version", "-v", callback=version_callback, is_eager=True, help="显示版本号"),
    ] = None,
) -> None:
    """打开本机网页或执行指定命令。"""
