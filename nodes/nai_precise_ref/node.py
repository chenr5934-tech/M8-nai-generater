"""M8 · NAI 精准参考（Precise Reference / director_reference）。

负责：把图整理成官方那组 ``director_reference_*`` 字段要的载荷，外加模式和两个强度。

不负责：判断模型认不认 —— 只有 V4.5 Full 与 V4.5 Curated 支持，而且官方明确写了
不能和风格参考（Vibe）或局部重绘同时用。这三条限制在主节点拼请求体时校验，
那里能一次把冲突说清楚。
"""

from __future__ import annotations

from ...core.errors import NaiError
from ...core.image_utils import b64, prepare_reference_png, tensor_to_png_bytes
from ...core.log import log, warn
from ...core.nai_models import MAX_PRECISE_REFS
from ...core.nai_params import PreciseRef
from ...core.types import TYPE_PRECISE, PreciseRefBundle

# 下拉里露给用户看的，和真正发给服务端的字段值是两回事
MODE_CHOICES: dict[str, str] = {
    "角色 + 风格（character&style）": "character&style",
    "仅风格（style）": "style",
    "仅角色（character）": "character",
}


class M8NAIPreciseReference:
    DESCRIPTION = "把参考图打包成 NovelAI 的精准参考（仅 V4.5）"
    CATEGORY = "M8/NAI 云生图"

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "image": (
                    "IMAGE",
                    {
                        "tooltip": (
                            "参考图。batch 里每张算一个精准参考，最多 "
                            f"{MAX_PRECISE_REFS} 张。"
                            "服务端只认 1024x1536 和 1536x1024 两种尺寸，"
                            "别的尺寸一律回 500，所以这里会无条件把图 contain 到这两个尺寸之一"
                            "（横图用 1536x1024，竖图和方图用 1024x1536），黑底居中"
                        )
                    },
                ),
                "mode": (
                    list(MODE_CHOICES.keys()),
                    {
                        "default": list(MODE_CHOICES.keys())[0],
                        "tooltip": (
                            "参考图用来提什么：人物特征、画风，还是两者都要。"
                            "选错会直接改变成图观感，人物和画风拆开试最稳"
                        ),
                    },
                ),
                "strength": (
                    "FLOAT",
                    {
                        "default": 1.0,
                        "min": 0.0,
                        "max": 1.0,
                        "step": 0.01,
                        "tooltip": "参考强度（director_reference_strength_values）。官方默认 1.0",
                    },
                ),
                "fidelity": (
                    "FLOAT",
                    {
                        "default": 1.0,
                        "min": 0.0,
                        "max": 1.0,
                        "step": 0.01,
                        "tooltip": (
                            "保真度（director_reference_secondary_strength_values）。"
                            "越高越贴近参考图本身的样子，官方默认 1.0"
                        ),
                    },
                ),
            },
        }

    RETURN_TYPES = (TYPE_PRECISE,)
    RETURN_NAMES = ("precise",)
    FUNCTION = "execute"
    OUTPUT_NODE = False

    def execute(self, image, mode, strength, fidelity):
        if image is None:
            raise NaiError("M8-NAI-010", message="精准参考没接到图")

        mode_value = MODE_CHOICES.get(mode, "character&style")

        count = int(image.shape[0]) if hasattr(image, "shape") and len(image.shape) == 4 else 1
        if count > MAX_PRECISE_REFS:
            warn(f"精准参考给了 {count} 张，只取前 {MAX_PRECISE_REFS} 张")
            count = MAX_PRECISE_REFS

        items: list[PreciseRef] = []
        for index in range(count):
            # exact=True：服务端只认 1024x1536 / 1536x1024，别的尺寸直接 500
            png = prepare_reference_png(tensor_to_png_bytes(image, index), exact=True)
            items.append(
                PreciseRef(
                    payload=b64(png),
                    mode=mode_value,
                    strength=float(strength),
                    fidelity=float(fidelity),
                )
            )

        log(f"精准参考打包 {len(items)} 张，模式 {mode_value}，强度 {strength:.2f}，保真 {fidelity:.2f}")
        return (PreciseRefBundle(items=items),)
