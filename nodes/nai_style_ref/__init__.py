"""M8 · NAI 风格参考。"""

from .node import M8NAIStyleReference

NODE_CLASS_MAPPINGS = {
    "M8_NAIStyleReference": M8NAIStyleReference,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "M8_NAIStyleReference": "M8 · NAI 风格参考",
}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
