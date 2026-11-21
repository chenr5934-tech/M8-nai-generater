"""够用的 MessagePack 解包器。

为什么自己写：V5 的流式接口返回的是一帧帧 MessagePack，而我们不想为了这一个
用途把 msgpack 拉成第三方依赖（ComfyUI 的插件装依赖是最容易出事的环节）。

只实现解包，不实现打包 —— 请求体永远是 JSON。支持的子集覆盖了 NovelAI 实际会发的
全部类型：map / array / str / bin / int / float / bool / nil / ext。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Any, Iterator

__all__ = ["Ext", "unpack", "unpack_all", "iter_frames", "looks_like_frames"]


class MsgpackError(ValueError):
    """解不了就是解不了，别静默返回半个对象。"""


@dataclass(frozen=True)
class Ext:
    """扩展类型。NovelAI 的帧里暂时没见到，但留着不会错。"""

    type_code: int
    data: bytes


def _read_uint(data: bytes, pos: int, size: int) -> tuple[int, int]:
    if pos + size > len(data):
        raise MsgpackError(f"读 uint{size * 8} 越界：需要 {size} 字节，剩 {len(data) - pos}")
    return int.from_bytes(data[pos : pos + size], "big"), pos + size


def _read_int(data: bytes, pos: int, size: int) -> tuple[int, int]:
    if pos + size > len(data):
        raise MsgpackError(f"读 int{size * 8} 越界：需要 {size} 字节，剩 {len(data) - pos}")
    return int.from_bytes(data[pos : pos + size], "big", signed=True), pos + size


def _decode(data: bytes, pos: int, depth: int = 0) -> tuple[Any, int]:
    if depth > 64:
        raise MsgpackError("嵌套超过 64 层，判定为异常数据")
    if pos >= len(data):
        raise MsgpackError("读到结尾了但对象还没解完")

    marker = data[pos]
    pos += 1

    # positive fixint
    if marker <= 0x7F:
        return marker, pos
    # negative fixint
    if marker >= 0xE0:
        return marker - 0x100, pos

    # fixmap
    if 0x80 <= marker <= 0x8F:
        return _decode_map(data, pos, marker & 0x0F, depth)
    # fixarray
    if 0x90 <= marker <= 0x9F:
        return _decode_array(data, pos, marker & 0x0F, depth)
    # fixstr
    if 0xA0 <= marker <= 0xBF:
        return _decode_str(data, pos, marker & 0x1F)

    if marker == 0xC0:
        return None, pos
    if marker == 0xC2:
        return False, pos
    if marker == 0xC3:
        return True, pos
    if marker == 0xC4:
        length, pos = _read_uint(data, pos, 1)
        return _decode_bin(data, pos, length)
    if marker == 0xC5:
        length, pos = _read_uint(data, pos, 2)
        return _decode_bin(data, pos, length)
    if marker == 0xC6:
        length, pos = _read_uint(data, pos, 4)
        return _decode_bin(data, pos, length)
    if marker == 0xC7:
        length, pos = _read_uint(data, pos, 1)
        return _decode_ext(data, pos, length)
    if marker == 0xC8:
        length, pos = _read_uint(data, pos, 2)
        return _decode_ext(data, pos, length)
    if marker == 0xC9:
        length, pos = _read_uint(data, pos, 4)
        return _decode_ext(data, pos, length)
    if marker == 0xCA:
        if pos + 4 > len(data):
            raise MsgpackError("读 float32 越界")
        return struct.unpack(">f", data[pos : pos + 4])[0], pos + 4
    if marker == 0xCB:
        if pos + 8 > len(data):
            raise MsgpackError("读 float64 越界")
        return struct.unpack(">d", data[pos : pos + 8])[0], pos + 8
    if marker == 0xCC:
        return _read_uint(data, pos, 1)
    if marker == 0xCD:
        return _read_uint(data, pos, 2)
    if marker == 0xCE:
        return _read_uint(data, pos, 4)
    if marker == 0xCF:
        return _read_uint(data, pos, 8)
    if marker == 0xD0:
        return _read_int(data, pos, 1)
    if marker == 0xD1:
        return _read_int(data, pos, 2)
    if marker == 0xD2:
        return _read_int(data, pos, 4)
    if marker == 0xD3:
        return _read_int(data, pos, 8)
    # fixext 1/2/4/8/16
    if 0xD4 <= marker <= 0xD8:
        size = 1 << (marker - 0xD4)
        return _decode_ext(data, pos, size)
    if marker == 0xD9:
        length, pos = _read_uint(data, pos, 1)
        return _decode_str(data, pos, length)
    if marker == 0xDA:
        length, pos = _read_uint(data, pos, 2)
        return _decode_str(data, pos, length)
    if marker == 0xDB:
        length, pos = _read_uint(data, pos, 4)
        return _decode_str(data, pos, length)
    if marker == 0xDC:
        length, pos = _read_uint(data, pos, 2)
        return _decode_array(data, pos, length, depth)
    if marker == 0xDD:
        length, pos = _read_uint(data, pos, 4)
        return _decode_array(data, pos, length, depth)
    if marker == 0xDE:
        length, pos = _read_uint(data, pos, 2)
        return _decode_map(data, pos, length, depth)
    if marker == 0xDF:
        length, pos = _read_uint(data, pos, 4)
        return _decode_map(data, pos, length, depth)

    raise MsgpackError(f"不认识的 marker 0x{marker:02x}（偏移 {pos - 1}）")


def _decode_str(data: bytes, pos: int, length: int) -> tuple[str, int]:
    if pos + length > len(data):
        raise MsgpackError(f"读 str 越界：要 {length} 字节，剩 {len(data) - pos}")
    raw = data[pos : pos + length]
    pos += length
    try:
        return raw.decode("utf-8"), pos
    except UnicodeDecodeError:
        # 不是文本就当二进制吐回去，上层自己判断
        return raw.hex(), pos


def _decode_bin(data: bytes, pos: int, length: int) -> tuple[bytes, int]:
    if pos + length > len(data):
        raise MsgpackError(f"读 bin 越界：要 {length} 字节，剩 {len(data) - pos}")
    return data[pos : pos + length], pos + length


def _decode_ext(data: bytes, pos: int, length: int) -> tuple[Ext, int]:
    if pos >= len(data):
        raise MsgpackError("读 ext 时缺 type code")
    type_code = data[pos]
    pos += 1
    if pos + length > len(data):
        raise MsgpackError(f"读 ext 载荷越界：要 {length} 字节，剩 {len(data) - pos}")
    return Ext(type_code, data[pos : pos + length]), pos + length


def _decode_array(data: bytes, pos: int, length: int, depth: int) -> tuple[list, int]:
    if length > len(data):
        raise MsgpackError(f"array 长度 {length} 超过剩余字节数，判定为坏数据")
    items = []
    for _ in range(length):
        value, pos = _decode(data, pos, depth + 1)
        items.append(value)
    return items, pos


def _decode_map(data: bytes, pos: int, length: int, depth: int) -> tuple[dict, int]:
    if length > len(data):
        raise MsgpackError(f"map 长度 {length} 超过剩余字节数，判定为坏数据")
    result: dict[Any, Any] = {}
    for _ in range(length):
        key, pos = _decode(data, pos, depth + 1)
        value, pos = _decode(data, pos, depth + 1)
        result[key] = value
    return result, pos


def unpack(data: bytes) -> Any:
    """解第一个对象，返回它本身。尾部还有字节不报错。"""
    value, _ = _decode(data, 0)
    return value


def unpack_all(data: bytes) -> list[Any]:
    """把一段连续 msgpack 全部解完（帧里偶尔会塞多个对象）。"""
    out: list[Any] = []
    pos = 0
    while pos < len(data):
        value, pos = _decode(data, pos)
        out.append(value)
    return out


def looks_like_frames(data: bytes) -> bool:
    """判断是不是「4 字节大端长度 + 载荷」的帧格式。

    前 4 字节解出来的长度必须落在 (0, 剩余字节数] 之间，且载荷首字节是个合法的
    msgpack map marker（0x8x 定长 map，或 0xde/0xdf 变长 map）。SSE 文本的前 4 字节
    是 "data"，换算成整数是十几亿，会被这一条直接否掉。
    """
    if len(data) < 5:
        return False
    length = int.from_bytes(data[:4], "big")
    if length <= 0 or length > len(data) - 4:
        return False
    marker = data[4]
    return 0x80 <= marker <= 0x8F or marker in (0xDE, 0xDF)


def iter_frames(data: bytes) -> Iterator[Any]:
    """按帧切开并逐个解包。遇到长度对不上就停，不抛 —— 半截数据也能拿回前面的结果。"""
    pos = 0
    total = len(data)
    while pos + 4 <= total:
        length = int.from_bytes(data[pos : pos + 4], "big")
        pos += 4
        if length <= 0 or pos + length > total:
            return
        try:
            yield unpack(data[pos : pos + length])
        except MsgpackError:
            return
        pos += length
