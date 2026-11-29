"""把三个功能包里的节点汇到一张表。

加节点只需要在下面多 import 一行并合并进去 —— 但"加节点不改清单"在这里做不到：
ComfyUI 的插件入口必须有个地方列全，这是 V1 节点 API 的硬性要求。
"""

from __future__ import annotations

from ..core.log import warn
from . import nai_artist_mixer, nai_generater, nai_precise_ref, nai_style_ref

_PACKAGES = (nai_artist_mixer, nai_generater, nai_style_ref, nai_precise_ref)

NODE_CLASS_MAPPINGS: dict[str, type] = {}
NODE_DISPLAY_NAME_MAPPINGS: dict[str, str] = {}

for _package in _PACKAGES:
    _classes = getattr(_package, "NODE_CLASS_MAPPINGS", {})
    _names = getattr(_package, "NODE_DISPLAY_NAME_MAPPINGS", {})
    for _key, _value in _classes.items():
        if _key in NODE_CLASS_MAPPINGS:
            warn(f"节点类名撞车：{_key}，后一个被忽略")
            continue
        NODE_CLASS_MAPPINGS[_key] = _value
        NODE_DISPLAY_NAME_MAPPINGS[_key] = _names.get(_key, _key)

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
