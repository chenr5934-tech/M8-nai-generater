"""参考图整理规则。

这里锁的是踩出来的那条线：``prepare_reference_png(..., exact=True)`` 的输出
必须正好是 1024x1536 或 1536x1024 —— 精准参考（director_reference）对别的尺寸
一律回 500，服务端不给原因。风格参考（exact=False）则保留原尺寸，只把边长
补到 64 的倍数，因为 V3 的 vibe transfer 自己不挑尺寸。
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _bootstrap import load_plugin  # noqa: E402

load_plugin()

from PIL import Image  # noqa: E402

from m8nai.core.image_utils import prepare_reference_png  # noqa: E402

FAILS: list[str] = []


def check(condition: bool, label: str) -> None:
    if condition:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label}")
        FAILS.append(label)


def png_bytes(width: int, height: int, color=(120, 60, 200)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buffer, "PNG")
    return buffer.getvalue()


def size_of(data: bytes) -> tuple[int, int]:
    return Image.open(io.BytesIO(data)).size


def main() -> int:
    exact_targets = {(1024, 1536), (1536, 1024)}

    print("[1] exact=True：竖图落到 1024x1536")
    for source in [(512, 768), (896, 1152), (2000, 3000), (1024, 1024)]:
        got = size_of(prepare_reference_png(png_bytes(*source), exact=True))
        check(got == (1024, 1536), f"{source} -> {got}")

    print("[2] exact=True：横图落到 1536x1024")
    for source in [(768, 512), (1152, 896), (3000, 2000)]:
        got = size_of(prepare_reference_png(png_bytes(*source), exact=True))
        check(got == (1536, 1024), f"{source} -> {got}")

    print("[3] exact=True：正方形按竖版处理（width >= height 才算横）")
    got = size_of(prepare_reference_png(png_bytes(700, 700), exact=True))
    check(got == (1024, 1536), f"700x700 -> {got}")

    print("[4] exact=True：极小图也不报错，仍然给到目标尺寸")
    got = size_of(prepare_reference_png(png_bytes(8, 8), exact=True))
    check(got in exact_targets, f"8x8 -> {got}")

    print("[5] exact=False：小图保持原尺寸，只补到 64 的倍数")
    got = size_of(prepare_reference_png(png_bytes(887, 1182)))
    check(got == (896, 1152), f"887x1182 -> {got}（不该被拉成 1024x1536）")

    print("[6] exact=False：超大图落到 contain 的目标框")
    got = size_of(prepare_reference_png(png_bytes(2000, 3000)))
    check(got == (1024, 1536), f"2000x3000 -> {got}")

    print("[7] 坏字节报 012")
    try:
        prepare_reference_png(b"not a png", exact=True)
    except Exception as exc:  # noqa: BLE001
        check(getattr(exc, "code", "") == "M8-NAI-012", f"报的是 012（实际 {getattr(exc, 'code', exc)}）")
    else:
        check(False, "坏字节应该报错")

    print()
    if FAILS:
        print(f"失败 {len(FAILS)} 项")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
