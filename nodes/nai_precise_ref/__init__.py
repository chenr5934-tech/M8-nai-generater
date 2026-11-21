"""M8 · NAI 精准参考。"""

from .node import M8NAIPreciseReference

NODE_CLASS_MAPPINGS = {
    "M8_NAIPreciseReference": M8NAIPreciseReference,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "M8_NAIPreciseReference": "M8 · NAI 精准参考",
}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
