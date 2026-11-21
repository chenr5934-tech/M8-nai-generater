"""M8 · NAI 生图（主节点）。"""

from .node import M8NAIapiGenerater

NODE_CLASS_MAPPINGS = {
    "M8_NAIapiGenerater": M8NAIapiGenerater,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "M8_NAIapiGenerater": "M8 NAIapi generater",
}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
