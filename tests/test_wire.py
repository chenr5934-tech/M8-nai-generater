"""线上字节的解析：ZIP 响应、V5 流式帧、SSE 兜底。

这三条路任何一条走错，成图就会变成"服务端明明返回了东西，节点却说没图"。
所以这里用自己手搓的字节来钉死解析行为，不依赖网络。

跑法（在项目根）：

    <ComfyUI>/python/python.exe tests/test_wire.py
"""

from __future__ import annotations

import io
import struct
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _bootstrap import load_plugin  # noqa: E402

load_plugin()

from m8nai.core import msgpack_lite  # noqa: E402
from m8nai.core.errors import NaiError  # noqa: E402
from m8nai.core.nai_client import (  # noqa: E402
    _pick_anlas,
    extract_zip_pngs,
    format_account,
    parse_stream_pngs,
)

FAILS: list[str] = []

FAKE_PNG = b"\x89PNG\r\n\x1a\n" + b"whatever"


def check(condition: bool, message: str) -> None:
    if condition:
        print(f"  ok   {message}")
    else:
        print(f"  FAIL {message}")
        FAILS.append(message)


# ---------------------------------------------------------------- 造字节

def _encode_str(text: str) -> bytes:
    raw = text.encode("utf-8")
    if len(raw) < 32:
        return bytes([0xA0 | len(raw)]) + raw
    return b"\xd9" + bytes([len(raw)]) + raw


def _encode_int(value: int) -> bytes:
    if 0 <= value < 128:
        return bytes([value])
    if -32 <= value < 0:
        return bytes([0x100 + value])
    return b"\xce" + struct.pack(">I", value)


def _encode_bin(data: bytes) -> bytes:
    if len(data) < 256:
        return b"\xc4" + bytes([len(data)]) + data
    return b"\xc5" + struct.pack(">H", len(data)) + data


def _encode_map(pairs: dict) -> bytes:
    out = bytes([0x80 | len(pairs)])
    for key, value in pairs.items():
        out += _encode_str(key)
        if isinstance(value, str):
            out += _encode_str(value)
        elif isinstance(value, int):
            out += _encode_int(value)
        elif isinstance(value, bytes):
            out += _encode_bin(value)
        else:
            raise TypeError(value)
    return out


def frame(payload: dict) -> bytes:
    body = _encode_map(payload)
    return struct.pack(">I", len(body)) + body


def main() -> int:
    print("[1] MessagePack 基础类型")
    check(msgpack_lite.unpack(_encode_str("final")) == "final", "字符串往返")
    check(msgpack_lite.unpack(_encode_int(42)) == 42, "正整数往返")
    check(msgpack_lite.unpack(_encode_bin(b"abc")) == b"abc", "bin 往返")
    check(msgpack_lite.unpack(_encode_map({"a": 1})) == {"a": 1}, "map 往返")

    print("[2] 单帧解码")
    one = frame({"event_type": "final", "image": FAKE_PNG, "samp_ix": 0})
    check(msgpack_lite.looks_like_frames(one), "认得出是帧")
    frames = list(msgpack_lite.iter_frames(one))
    check(len(frames) == 1, "解出 1 帧")
    check(frames[0]["event_type"] == "final", "event_type = final")
    check(frames[0]["image"] == FAKE_PNG, "image 字节完整")
    check(frames[0]["samp_ix"] == 0, "samp_ix = 0")

    print("[3] 多帧串起来")
    many = (
        frame({"event_type": "intermediate", "image": b"x", "samp_ix": 0, "step_ix": 3})
        + frame({"event_type": "final", "image": FAKE_PNG, "samp_ix": 0})
        + frame({"event_type": "final", "image": FAKE_PNG + b"2", "samp_ix": 1})
    )
    check(len(list(msgpack_lite.iter_frames(many))) == 3, "三帧都解出来")
    pngs = parse_stream_pngs(many)
    check(len(pngs) == 2, "只取 final，得 2 张")
    check(pngs[0] == FAKE_PNG, "第一张是 samp_ix=0 的图")
    check(pngs[1] == FAKE_PNG + b"2", "第二张是 samp_ix=1 的图")

    print("[4] intermediate 不算成品")
    only_mid = frame({"event_type": "intermediate", "image": FAKE_PNG, "samp_ix": 0, "step_ix": 1})
    try:
        parse_stream_pngs(only_mid)
    except NaiError as error:
        check(error.code == "M8-NAI-006", f"只有中间帧时报没图（{error.code}）")
    else:
        check(False, "只有中间帧时应当报错")

    print("[5] 服务端在流里报错")
    err = frame({"event_type": "error", "message": "out of anlas", "samp_ix": 0})
    try:
        parse_stream_pngs(err)
    except NaiError as error:
        check(
            error.code in ("M8-NAI-014", "M8-NAI-007"),
            f"流内 error 事件被翻译成 {error.code}",
        )
    else:
        check(False, "流内 error 事件应当抛错")

    print("[6] SSE 兜底")
    sse = (
        b'data: {"event_type": "final", "image": "aGVsbG8=", "samp_ix": 0}\n\n'
    )
    parsed = parse_stream_pngs(sse)
    check(parsed == [b"hello"], f"SSE 的 base64 图被解出来（{parsed!r}）")

    print("[7] 完全认不出的字节")
    try:
        parse_stream_pngs(b"\x00\x00\x00\x00garbage")
    except NaiError as error:
        check(error.code == "M8-NAI-007", f"垃圾字节报流解析失败（{error.code}）")
    else:
        check(False, "垃圾字节应当报错")

    print("[8] ZIP 响应")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("image_0.png", FAKE_PNG)
        archive.writestr("image_1.png", FAKE_PNG + b"1")
        archive.writestr("note.txt", b"ignore me")
    pngs = extract_zip_pngs(buffer.getvalue())
    check(len(pngs) == 2, "只取图片 entry，忽略 txt")
    check(pngs[0] == FAKE_PNG, "第一张顺序正确")

    print("[9] 不是 ZIP 的响应")
    try:
        extract_zip_pngs(b'{"ok": false, "result": {"message": "bad token"}}')
    except NaiError as error:
        check(error.code == "M8-NAI-005", f"非 ZIP 报 005（{error.code}）")
        check("bad token" in (error.detail or ""), "detail 里带了响应正文，好排查")
    else:
        check(False, "非 ZIP 应当报错")

    print("[10] Anlas 余额的挖掘路径")
    check(_pick_anlas({"anlasBalance": 9032}) == 9032, "顶层就有")
    check(_pick_anlas({"subscription": {"anlasBalance": 811}}) == 811, "挂在 subscription 下")
    check(_pick_anlas({"priority": {"anlasBalance": 12}}) == 12, "挂在 priority 下")
    check(_pick_anlas({"subscription": {"perks": {"anlasBalance": 7}}}) == 7, "挂在 perks 下")
    check(_pick_anlas({"subscription": {"tier": 3}}) is None, "一个都没有就返回 None")
    check(_pick_anlas({"anlasBalance": True}) is None, "布尔值不算数字")

    print("[11] 余额文本：Anlas 与快速生成次数分得开")
    text = format_account({"ok": True, "tier_label": "Opus", "active": True, "anlas": 9032,
                           "priority": 1200, "priority_max": 1000, "usage_percent": 47,
                           "expires_at": 1797048124, "steps_left": 9127})
    check("Anlas 9032" in text, f"有 Anlas 就报 Anlas（{text!r}）")
    check("配额剩余 47%" in text, "带上配额百分比")
    check("1200" not in text, "有 Anlas 时不再混进快速生成次数")

    text = format_account({"ok": True, "tier_label": "Tablet", "active": False, "anlas": None,
                           "priority": 300, "priority_max": 500, "usage_percent": -1})
    check("快速生成 300 / 500" in text, f"没有 Anlas 就报次数（{text!r}）")
    check("（已过期）" in text, "过期要写明")
    check("配额剩余" not in text, "usage_percent 为 -1 表示没有，不显示")

    print()
    if FAILS:
        print(f"失败 {len(FAILS)} 项")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
