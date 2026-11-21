"""节点之间传递的载荷类型。

ComfyUI 的自定义类型没有注册表，靠 ``RETURN_TYPES`` 里的字符串对齐。这里把两个
参考节点的输出做成显式的 dataclass，主节点拿到后先验类型 —— 免得有人把一张
IMAGE 直接连到参考口上，然后在 deep 里炸出一堆看不懂的错。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .errors import NaiError
from .nai_params import PreciseRef, StyleRef

TYPE_STYLE = "M8_NAI_STYLE"
TYPE_PRECISE = "M8_NAI_PRECISE"


@dataclass
class StyleRefBundle:
    items: list[StyleRef] = field(default_factory=list)

    def __len__(self) -> int:
        return len(self.items)


@dataclass
class PreciseRefBundle:
    items: list[PreciseRef] = field(default_factory=list)

    def __len__(self) -> int:
        return len(self.items)


def as_style_bundle(value) -> StyleRefBundle:
    if value is None:
        return StyleRefBundle()
    if isinstance(value, StyleRefBundle):
        return value
    raise NaiError(
        "M8-NAI-009",
        message="风格参考口接错了东西",
        detail=f"需要 M8_NAI_STYLE，收到的是 {type(value).__name__}",
        hint="把「M8 · NAI 风格参考」节点的 style 输出接到这里",
    )


def as_precise_bundle(value) -> PreciseRefBundle:
    if value is None:
        return PreciseRefBundle()
    if isinstance(value, PreciseRefBundle):
        return value
    raise NaiError(
        "M8-NAI-009",
        message="精准参考口接错了东西",
        detail=f"需要 M8_NAI_PRECISE，收到的是 {type(value).__name__}",
        hint="把「M8 · NAI 精准参考」节点的 precise 输出接到这里",
    )
