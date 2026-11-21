"""在 ComfyUI 的 IMAGE 张量与 PNG 字节之间来回。

ComfyUI 的 IMAGE 是 ``torch.Tensor``，形状 ``[B, H, W, C]``，``float32``，值域 0..1，
通道顺序 RGB。NovelAI 那边要的是 base64 编码的 PNG 字节流。这里负责两头的转换，
外加载官网对参考图的两条硬要求：最长边不超过 1536、边长必须是 64 的倍数。
"""

from __future__ import annotations

import base64
import io

from PIL import Image

from .errors import NaiError


def _to_uint8(image: Image.Image) -> Image.Image:
    # 16 位深 / 调色板 / CMYK 一律先规整成 8 位 RGB，否则下方 tobytes 出来的通道数对不上
    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        background = Image.new("RGB", image.size, (0, 0, 0))
        background.paste(image, mask=image.split()[-1])
        return background
    if image.mode != "RGB":
        return image.convert("RGB")
    return image


def tensor_to_pil(tensor, index: int = 0) -> Image.Image:
    """从批次里取第 index 张，转成 PIL。像素值先夹到 0..1 再放大到 0..255。"""
    import numpy as np

    if tensor is None:
        raise NaiError("M8-NAI-010")
    try:
        frame = tensor[index] if getattr(tensor, "ndim", 0) == 4 else tensor
    except IndexError as exc:
        raise NaiError("M8-NAI-010", detail=f"批次只有 {len(tensor)} 张，取不到第 {index} 张") from exc

    array = frame.detach().cpu().numpy() if hasattr(frame, "detach") else np.asarray(frame)
    array = np.clip(array, 0.0, 1.0)
    if array.ndim == 2:  # 灰度
        array = np.stack([array] * 3, axis=-1)
    if array.shape[-1] == 1:
        array = np.repeat(array, 3, axis=-1)
    if array.shape[-1] > 3:  # 丢掉 alpha
        array = array[..., :3]
    return Image.fromarray((array * 255.0 + 0.5).astype(np.uint8), mode="RGB")


def pil_to_png_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    _to_uint8(image).save(buffer, format="PNG")
    return buffer.getvalue()


def tensor_to_png_bytes(tensor, index: int = 0) -> bytes:
    return pil_to_png_bytes(tensor_to_pil(tensor, index))


def png_bytes_to_tensor(data: bytes):
    """PNG 字节 -> [1, H, W, 3] 的 ComfyUI 张量。"""
    import numpy as np
    import torch

    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except Exception as exc:  # noqa: BLE001 - PIL 抛的异常类型很杂
        raise NaiError("M8-NAI-012", detail=f"{type(exc).__name__}: {exc}") from exc

    array = np.asarray(_to_uint8(image), dtype=np.float32) / 255.0
    return torch.from_numpy(array)[None, ...]


def batch_tensors(tensors: list):
    """把若干 [1,H,W,3] 拼成 [B,H,W,3]。尺寸不一致的按左上角裁 / 黑底补齐。"""
    import torch

    if not tensors:
        raise NaiError("M8-NAI-006")
    if len(tensors) == 1:
        return tensors[0]

    height = max(int(t.shape[1]) for t in tensors)
    width = max(int(t.shape[2]) for t in tensors)
    padded = []
    for t in tensors:
        h, w = int(t.shape[1]), int(t.shape[2])
        if (h, w) == (height, width):
            padded.append(t)
            continue
        canvas = torch.zeros((1, height, width, 3), dtype=t.dtype)
        canvas[:, :h, :w, :] = t
        padded.append(canvas)
    return torch.cat(padded, dim=0)


def prepare_reference_png(data: bytes, *, exact: bool = False) -> bytes:
    """按官网的做法整理参考图。

    ``exact=False``（风格参考用，服务端不挑尺寸）：

    - 任一边超过 1536：按 contain 缩放到 1024x1536 或 1536x1024，黑底居中
    - 边长不是 64 的倍数：向上补到最近的 64，黑底铺满

    ``exact=True``（精准参考专用）：**无条件** contain 到 1024x1536 或 1536x1024。

    这条规则不在任何文档里，是踩出来的：``director_reference_images`` 只认
    1024x1536 和 1536x1024 两种尺寸，别的尺寸（含 896x1152、512x512、64x64）
    一律回 500 Internal Server Error，服务端不给原因。官方客户端对超过 1536
    的图也走同一条 contain 路径，说明服务端那边本来就是这个期待。
    """
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except Exception as exc:  # noqa: BLE001
        raise NaiError("M8-NAI-012", detail=f"{type(exc).__name__}: {exc}") from exc

    image = _to_uint8(image)
    width, height = image.size

    if exact:
        # 正方形按竖版走：width > height 才算横图
        target_w, target_h = (1536, 1024) if width > height else (1024, 1536)
        image.thumbnail((target_w, target_h), Image.LANCZOS)
        canvas = Image.new("RGB", (target_w, target_h), (0, 0, 0))
        canvas.paste(image, ((target_w - image.width) // 2, (target_h - image.height) // 2))
        return pil_to_png_bytes(canvas)

    if width > 1536 or height > 1536:
        target_w, target_h = (1536, 1024) if width > height else (1024, 1536)
        image.thumbnail((target_w, target_h), Image.LANCZOS)
        canvas = Image.new("RGB", (target_w, target_h), (0, 0, 0))
        canvas.paste(image, ((target_w - image.width) // 2, (target_h - image.height) // 2))
        image = canvas
        width, height = image.size

    def nearest64(value: int) -> int:
        return max(64, ((value + 32) // 64) * 64)

    padded_w, padded_h = nearest64(width), nearest64(height)
    if (padded_w, padded_h) != (width, height):
        canvas = Image.new("RGB", (padded_w, padded_h), (0, 0, 0))
        canvas.paste(image, (0, 0))
        image = canvas

    return pil_to_png_bytes(image)


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def to_data_url(png_bytes: bytes) -> str:
    return "data:image/png;base64," + b64(png_bytes)
