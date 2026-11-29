"""画师串组合节点。"""

from .node import M8NAIArtistMixer

NODE_CLASS_MAPPINGS = {
    "M8_NAIArtistMixer": M8NAIArtistMixer,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "M8_NAIArtistMixer": "M8 · NAI 画师串组合",
}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
