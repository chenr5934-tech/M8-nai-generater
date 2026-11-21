"""M8 · NAI 风格参考（Style Reference / Vibe Transfer）。

负责：把一批图整理成 NovelAI 要的参考载荷（PNG 整流 + base64 + 强度）。

不负责：决定这个模型认不认风格参考 —— 那是主节点的事。这里只负责打包，
主节点在拼请求体时按模型判断能不能用，用不了会明确报错。

V4 系要先把图送到 /ai/encode-vibe 编成 Vibe 再用，这一步放在主节点做：
只有那里知道用户最终选了哪个模型，也就知道该拿哪个 model ID 去编码。
"""

from __future__ import annotations

from ...core.errors import NaiError
from ...core.image_utils import b64, prepare_reference_png, tensor_to_png_bytes
from ...core.log import log, warn
from ...core.nai_models import MAX_STYLE_REFS
from ...core.nai_params import StyleRef
from ...core.types import TYPE_STYLE, StyleRefBundle


class M8NAIStyleReference:
    DESCRIPTION = "把参考图打包成 NovelAI 的风格参考（Vibe）"
    CATEGORY = "M8/NAI 云生图"

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "image": (
                    "IMAGE",
                    {
                        "tooltip": (
                            "参考图。batch 里每张算一个风格参考，最多 "
                            f"{MAX_STYLE_REFS} 张。会比主节点先接到参考口上"
                        )
                    },
                ),
                "strength": (
                    "FLOAT",
                    {
                        "default": 0.6,
                        "min": 0.0,
                        "max": 1.0,
                        "step": 0.01,
                        "tooltip": "参考强度。官方默认 0.6，越高越像参考图，也越容易盖住提示词",
                    },
                ),
                "information_extracted": (
                    "FLOAT",
                    {
                        "default": 1.0,
                        "min": 0.0,
                        "max": 1.0,
                        "step": 0.01,
                        "tooltip": (
                            "信息提取程度。1 是全部提取。"
                            "只在 V3 系生效：V4 系是先把图编码成 Vibe，这个值在编码时就定了"
                        ),
                    },
                ),
            },
        }

    RETURN_TYPES = (TYPE_STYLE,)
    RETURN_NAMES = ("style",)
    FUNCTION = "execute"
    OUTPUT_NODE = False

    def execute(self, image, strength, information_extracted):
        if image is None:
            raise NaiError("M8-NAI-010", message="风格参考没接到图")

        count = int(image.shape[0]) if hasattr(image, "shape") and len(image.shape) == 4 else 1
        if count > MAX_STYLE_REFS:
            warn(f"风格参考给了 {count} 张，只取前 {MAX_STYLE_REFS} 张")
            count = MAX_STYLE_REFS

        items: list[StyleRef] = []
        for index in range(count):
            png = prepare_reference_png(tensor_to_png_bytes(image, index))
            items.append(
                StyleRef(
                    payload=b64(png),
                    strength=float(strength),
                    information_extracted=float(information_extracted),
                    pre_encoded=False,
                )
            )

        log(f"风格参考打包 {len(items)} 张，强度 {strength:.2f}，提取 {information_extracted:.2f}")
        return (StyleRefBundle(items=items),)
