"""密钥的存取。

设计要点（都是踩过坑之后定的）：

- token 只存在服务端 ``data/credentials.json``，权限 0600。工作流 JSON 里永远不带明文。
- 存的时候一起记下 ``base_url``：这份 token 归哪个地址用。发请求前比对，
  地址对不上就不下发 —— 免得把 NovelAI 的 token 发给一个被改过的中转地址。
- 日志、报错、前端展示，一律只出现掩码。
"""

from __future__ import annotations

import json
import os
import time
from typing import Any

from .errors import NaiError
from .log import log
from .paths import CREDENTIALS_FILE, cred_file_mode, ensure_dirs

DEFAULT_BASE_URL = "https://image.novelai.net"
PROVIDER = "novelai"


def _read() -> dict[str, Any]:
    try:
        with open(CREDENTIALS_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, json.JSONDecodeError):
        # 文件坏了就当没配过：读的时候宽容，写的时候才小心
        return {}


def _write(data: dict[str, Any]) -> None:
    ensure_dirs()
    tmp = CREDENTIALS_FILE.with_suffix(".json.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.chmod(tmp, cred_file_mode())
        os.replace(tmp, CREDENTIALS_FILE)
    except OSError as exc:
        raise NaiError("M8-NAI-013", detail=str(exc)) from exc


def mask_key(key: str) -> str:
    """pst-abcdefgh...wxyz -> pst-****wxyz。

    短于 8 位就全遮 —— 露出来的部分比遮住的还多，那等于没遮。
    """
    key = (key or "").strip()
    if not key:
        return ""
    if len(key) < 8:
        return "*" * len(key)
    prefix = key[:4] if key[:4].isalnum() and "-" not in key[:4] else ""
    tail = key[-4:]
    return f"{prefix}****{tail}" if prefix else f"****{tail}"


def _norm_url(raw: str) -> str:
    return str(raw or "").strip().rstrip("/").lower()


def get_token() -> str:
    """取明文 token。只给服务端内部用，不要把它传到任何前端。"""
    return str(_read().get("api_key") or "")


def saved_base_url() -> str:
    return str(_read().get("base_url") or "")


def set_token(key: str, base_url: str = "") -> str:
    """存 token，返回掩码。传空串等于清除。"""
    key = (key or "").strip()
    data = _read()
    if key:
        data = {
            "api_key": key,
            "base_url": str(base_url or DEFAULT_BASE_URL).strip(),
            "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
    else:
        data = {}
    _write(data)
    log(f"密钥已{'保存' if key else '清除'}：{PROVIDER} -> {mask_key(key) or '（空）'}")
    return mask_key(key)


def list_keys() -> dict[str, str]:
    """给前端看的形状：{provider: 掩码}。"""
    return {PROVIDER: mask_key(get_token())}


def key_target_mismatch(target_url: str) -> bool:
    """存着 token，但目标地址不是它归属的那个。"""
    if not get_token():
        return False
    want = _norm_url(target_url)
    stored = _norm_url(saved_base_url())
    return bool(want) and want != stored


def resolve_token(node_token: str, target_url: str) -> str:
    """节点上填的优先，留空就用服务端存的 —— 但只在目标地址对得上时才用。

    三种「没有 token」要分清楚，否则用户看到「未配置」会莫名其妙：
    真没配过 / 配了但地址不符 / 节点上清空过。
    """
    node_token = (node_token or "").strip()
    if node_token:
        return node_token

    token = get_token()
    if not token:
        raise NaiError("M8-NAI-001")
    if key_target_mismatch(target_url):
        raise NaiError(
            "M8-NAI-002",
            detail=f"密钥归属 {saved_base_url()}，本次请求发往 {target_url}",
        )
    return token
