#!/usr/bin/env python3
"""用干净环境的解释器核对已安装制品；不依赖启动页固定文案。"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

import kan

package = Path(kan.__file__).resolve().parent
assert package.is_relative_to(Path(sys.prefix).resolve()), "package must come from the clean environment"
assert version("manmankan") == kan.__version__
assert not any(package.glob("*.json")), "package root must not contain local JSON data"
spa = package / "web" / "spa"
for entry in ("index.html", "example.html"):
    html = (spa / entry).read_text(encoding="utf-8")
    assets = re.findall(r'(?:src|href)="(\.?/assets/[^"]+)"', html)
    assert assets and all((spa / asset.lstrip("./")).is_file() for asset in assets), entry

command = Path(sys.executable).parent / ("kan.exe" if os.name == "nt" else "kan")
with tempfile.TemporaryDirectory(prefix="kan-installed-smoke-") as state:
    env = {
        **os.environ,
        "XDG_DATA_HOME": str(Path(state) / "data"),
        "XDG_CONFIG_HOME": str(Path(state) / "config"),
        "XDG_CACHE_HOME": str(Path(state) / "cache"),
        "KAN_NO_UPDATE_CHECK": "1",
        "KAN_NO_NAMES_BACKGROUND_REFRESH": "1",
        "NO_COLOR": "1",
    }
    if os.name == "nt":
        # 验证普通 Windows 父进程的默认管道，避免 CI 的 UTF-8 模式遮蔽启动失败。
        env["PYTHONUTF8"] = "0"
        env.pop("PYTHONIOENCODING", None)
    for args in (["--help"], ["--version"], ["web", "--help"]):
        result = subprocess.run(
            [str(command), *args], cwd=state, env=env,
            stdout=subprocess.PIPE, text=True, encoding="utf-8", check=True,
        )
        assert result.stdout.strip(), f"empty output for {args}"
    catalog = subprocess.run(
        [str(command), "ai", "--commands", "--format", "json"], cwd=state, env=env,
        stdout=subprocess.PIPE, text=True, encoding="utf-8", check=True,
    )
    assert {"trend", "study run", "discover", "experiment", "program", "follow", "replay", "cohorts", "dossier"} <= {
        item["name"] for item in json.loads(catalog.stdout)["commands"] if item["json_option"]
    }
    example = subprocess.check_output([str(command), "program", "--example", "pullback", "--event", "then(breakout, pullback, 5)"], cwd=state, env=env)
    checked = subprocess.run(
        [str(command), "program", "-", "--check"], input=example,
        cwd=state, env=env, stdout=subprocess.PIPE, check=True,
    )
    assert json.loads(checked.stdout)["program"]["event"] == json.loads(example)["event"]
    # 发布包要能读取本版新增的输入与参数模板。校验阶段无需本地行情。
    grid = subprocess.check_output(
        [str(command), "program", "--example", "regime", "--event", "close > open"], cwd=state, env=env,
    )
    validated = subprocess.run(
        [str(command), "program", "-", "--check"], input=grid, cwd=state, env=env,
        stdout=subprocess.PIPE, check=True,
    )
    program = json.loads(validated.stdout)["program"]
    assert program["historical_scope"] is not None and program["market"] and program["sweep"]["axes"]
    audit = subprocess.check_output(
        [str(command), "program", "--example", "audit", "--event", "close > open"], cwd=state, env=env,
    )
    options = json.loads(audit)["analysis"]
    assert options["only"] and options["audit"]["trace"]["status"] == "removed"
    schema = subprocess.check_output(
        [str(command), "program", "--schema", "--report", "trace"], cwd=state, env=env,
    )
    assert {"outcome", "status", "rule"} <= json.loads(schema)["properties"].keys()
    planned = subprocess.run(
        [str(command), "find", "--codes", "600519,000858", "--format", "json", "--dry-run"],
        cwd=state, env=env, stdout=subprocess.PIPE, text=True, encoding="utf-8", check=True,
    )
    payload = json.loads(planned.stdout)
    assert payload["mode"] == "query_plan"
    assert payload["data_plan"]["pool_size_estimate"] == 2
print(f"Installed package {kan.__version__}: entries, assets, and JSON contract passed.")
