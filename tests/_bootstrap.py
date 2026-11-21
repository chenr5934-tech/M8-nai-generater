"""把插件目录当成一个包加载进来。

目录名带连字符（ComfyUI-M8-nai-generater），不是合法的 Python 标识符，
所以不能用普通 import —— 这里借 importlib 把它挂到 "m8nai" 这个名字上。
ComfyUI 自己加载插件走的是同一套机制。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = "m8nai"


def load_plugin():
    if PACKAGE in sys.modules:
        return sys.modules[PACKAGE]

    spec = importlib.util.spec_from_file_location(
        PACKAGE,
        ROOT / "__init__.py",
        submodule_search_locations=[str(ROOT)],
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"加载不了插件入口：{ROOT / '__init__.py'}")

    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)
    return module
