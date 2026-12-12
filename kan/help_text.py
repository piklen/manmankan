"""日常用法由轻量入口和 Typer 共享，无需加载行情服务。"""


def root_help_text() -> str:
    return """慢慢看 · 本机 A 股研究

  kan                 打开网页
  kan 600519          打开个股
  kan add 600519      加入自选
  kan list            查看自选
  kan remove 600519   移出自选
  kan fetch           更新自选行情

  kan web --help      指定端口或关闭自动打开
  kan ai              AI 与脚本的完整命令目录
  kan --version       查看版本

历史价格不预示未来，仅供参考，不构成投资建议。"""


def print_root_help() -> None:
    print(root_help_text())
