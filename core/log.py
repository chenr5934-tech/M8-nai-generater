"""控制台日志。

直接 print 而不是走 logging：秋叶整合包改过根 logger 的格式，挂进去反而乱。
前缀统一加 [NAI]，搜起来能一眼拣出来。
"""

from __future__ import annotations

PREFIX = "[NAI]"


def _emit(level: str, message: str) -> None:
    tag = f"{PREFIX}[{level}]" if level else PREFIX
    print(f"{tag} {message}", flush=True)


def log(message: str) -> None:
    _emit("", message)


def warn(message: str) -> None:
    _emit("WARN", message)


def error(message: str) -> None:
    _emit("ERROR", message)


def banner(version: str, node_count: int) -> None:
    line = "-" * 56
    print(line, flush=True)
    print(f"  ComfyUI-M8-nai-generater  v{version}", flush=True)
    print(f"  节点 {node_count} 个 · 接口 image.novelai.net", flush=True)
    print(line, flush=True)
