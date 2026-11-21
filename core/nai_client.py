"""与 image.novelai.net 的通信。

只用标准库（urllib），不引入 requests / aiohttp —— 插件装依赖是这个生态里最容易
把别人环境弄坏的一步，而这里需要的东西 urllib 全都有。

两条链路：

- V3 / V4 / V4.5：``POST /ai/generate-image``，响应是 ZIP，里面每张图一个 entry
- V5：``POST /ai/generate-image-stream``，响应是 SSE（``data: {...}`` 文本行），
  取 ``event_type == "final"`` 的那些

两种响应格式都做了兜底：ZIP 认不出来就报 M8-NAI-005，流式认不出来就把头部字节
写进 detail，省得用户只看到一句「解析失败」。

另外有个 ``fetch_account`` 读 Anlas 余额和套餐，失败返回 ``{"ok": False}`` 而不抛，
余额查不到不该让生图失败。
"""

from __future__ import annotations

import gzip
import io
import json
import socket
import urllib.error
import urllib.request
import zipfile

from . import msgpack_lite
from .errors import NaiError, wrap
from .log import log, warn
from .nai_models import ACCOUNT_PATH, ENCODE_VIBE_PATH, GENERATE_PATH, GENERATE_STREAM_PATH, SUBSCRIPTION_PATH

DEFAULT_TIMEOUT = 300
USER_AGENT = "ComfyUI-M8-nai-generater/0.1 (+https://novelai.net)"

# 订阅档位。NovelAI 的 tier 是整数，0 起算：
# 0 = Paper（免费）、1 = Tablet、2 = Scroll、3 = Opus。
TIER_LABELS = {0: "Paper", 1: "Tablet", 2: "Scroll", 3: "Opus"}


def _headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "*/*",
        "User-Agent": USER_AGENT,
    }


def _decode_body(raw: bytes, encoding: str) -> bytes:
    encoding = (encoding or "").lower()
    if "gzip" in encoding:
        try:
            return gzip.decompress(raw)
        except OSError:
            return raw
    return raw


def _body_summary(body: dict) -> str:
    """把请求体压成一行摘要，出错时能直接看出这次发了什么。

    只挑关键字段，绝不碰 base64 大字段 —— 那几个动辄几 MB。
    """
    if not isinstance(body, dict):
        return ""
    params = body.get("parameters")
    if not isinstance(params, dict):
        params = {}
    parts = [f"model={body.get('model')}", f"action={body.get('action')}"]
    for key in ("width", "height", "steps", "sampler", "noise_schedule", "scale", "n_samples", "seed"):
        if key in params:
            parts.append(f"{key}={params[key]}")
    if "params_version" in params:
        parts.append(f"params_version={params['params_version']}")
    for key, label in (("reference_image_multiple", "风格参考"), ("director_reference_images", "精准参考")):
        value = params.get(key)
        if isinstance(value, list) and value:
            parts.append(f"{label}={len(value)}张")
    if "v4_prompt" in params:
        parts.append("v4_prompt=有")
    return " ".join(parts)


def _detail(message: str, snippet: str, context: str) -> str:
    """错误细节 = 服务端原话 + 本次实际发的参数。"""
    parts = [message or snippet]
    if context:
        parts.append(f"请求参数：{context}")
    return "\n".join(part for part in parts if part)


def _explain_error(status: int, raw: bytes, url: str, context: str = "") -> NaiError:
    """把服务端的错误体翻成人话。

    NovelAI 的错误体基本长这样：``{"ok": false, "result": {"message": "..."}}``，
    但 5xx 有时是纯文本或 Cloudflare 页面，所以三条路都要试。
    """
    snippet = raw[:400].decode("utf-8", "replace")
    message = ""
    try:
        parsed = json.loads(raw.decode("utf-8"))
        if isinstance(parsed, dict):
            result = parsed.get("result")
            if isinstance(result, dict):
                message = str(result.get("message") or "")
            message = message or str(parsed.get("message") or "")
    except (UnicodeDecodeError, json.JSONDecodeError):
        message = ""

    if status in (401, 403):
        return NaiError(
            "M8-NAI-004",
            message="密钥被拒绝（HTTP %d）" % status,
            hint="到 novelai.net 重新生成 Persistent API Token；免费档没有 API 权限",
            detail=_detail(message, snippet, context),
        )
    if status == 402:
        return NaiError(
            "M8-NAI-004",
            message="Anlas 不够了（HTTP 402）",
            hint="到官网看余额；参考图、Vibe 编码、大尺寸都会额外消耗",
            detail=_detail(message, snippet, context),
        )
    if status == 429:
        return NaiError(
            "M8-NAI-004",
            message="被限流了（HTTP 429）",
            hint="等一会儿再发；连产生图请把 n_samples 调低",
            detail=_detail(message, snippet, context),
        )
    if status >= 500:
        return NaiError(
            "M8-NAI-014",
            message="服务端出错（HTTP %d）" % status,
            hint="NovelAI 的 5xx 只回一句 Internal Server Error，原因得拿 detail 里的「请求参数」去比对："
            "inpainting 模型只能做局部重绘、宽高不得超过 1536×2048、"
            "精准参考图必须正好 1024×1536 或 1536×1024",
            detail=_detail(message, snippet, context),
        )
    return NaiError(
        "M8-NAI-004",
        message="接口返回 %d" % status,
        detail=_detail(message, snippet, context),
    )


def _post(url: str, token: str, body: dict, timeout: int = DEFAULT_TIMEOUT) -> bytes:
    payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=payload, headers=_headers(token), method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            return _decode_body(raw, response.headers.get("Content-Encoding", ""))
    except urllib.error.HTTPError as exc:
        raw = exc.read() if hasattr(exc, "read") else b""
        raise _explain_error(exc.code, raw, url, _body_summary(body)) from exc
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, socket.timeout):
            raise NaiError("M8-NAI-003", message="请求超时", detail=f"等了 {timeout} 秒没有回音") from exc
        raise wrap("M8-NAI-003", exc, detail=f"{url} -> {reason}") from exc
    except socket.timeout as exc:
        raise NaiError("M8-NAI-003", message="请求超时", detail=f"等了 {timeout} 秒没有回音") from exc


# ------------------------------------------------------------------ 账户


# anlasBalance 这个名字取自 NAI Launcher 的 UserSubscription 模型（app.so 里
# 它与 _UserSubscription@348177515 相邻），但官方没文档说它挂在哪一层。
# 下面按「顶层 → subscription → priority → perks」的顺序找，找不到就返回 None，
# 前端据此决定显示 Anlas 还是只显示快速生成次数。
_ANLAS_PATHS = (
    ("anlasBalance",),
    ("subscription", "anlasBalance"),
    ("priority", "anlasBalance"),
    ("subscription", "perks", "anlasBalance"),
)


def _pick_anlas(data: dict) -> "int | None":
    """从 /user/data 的返回里挖 Anlas 余额，挖不到返回 None。"""
    for path in _ANLAS_PATHS:
        node = data
        for key in path:
            if not isinstance(node, dict):
                node = None
                break
            node = node.get(key)
        if isinstance(node, (int, float)) and not isinstance(node, bool):
            return int(node)
    return None


def _fetch_subscription_anlas(base_url: str, token: str, timeout: int) -> "int | None":
    """``/user/data`` 里挖不到 Anlas 时，再去 ``/user/subscription`` 问一次。

    Launcher 的 UserSubscription 模型里带 anlasBalance，而那个模型对应的就是
    这个端点。多打一次只为把钱数对，况且只在缺字段时才发生。失败一律当作没有。
    """
    url = base_url.rstrip("/") + SUBSCRIPTION_PATH
    request = urllib.request.Request(url, headers=_headers(token), method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = _decode_body(response.read(), response.headers.get("Content-Encoding", ""))
        data = json.loads(raw.decode("utf-8"))
    except Exception:  # noqa: BLE001  余额是附加信息，任何失败都只是"没有"
        return None
    if not isinstance(data, dict):
        return None
    return _pick_anlas(data)


def fetch_account(base_url: str, token: str, timeout: int = 30) -> dict:
    """读账户信息：Anlas 余额、套餐档位、到期时间、训练步数。

    端点在 image.novelai.net 的 ``/user/data``。返回结构调整成扁平的几项，
    调用方不用去啃 ``subscription.perks`` 那层。

    失败不抛异常 —— 余额只是锦上添花的信息，查不到不该让整次生图失败。
    返回 ``{"ok": False, "error": "..."}`` 让调用方自己决定怎么显示。
    """
    url = base_url.rstrip("/") + ACCOUNT_PATH
    request = urllib.request.Request(url, headers=_headers(token), method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = _decode_body(response.read(), response.headers.get("Content-Encoding", ""))
    except urllib.error.HTTPError as exc:
        snippet = exc.read()[:200].decode("utf-8", "replace") if hasattr(exc, "read") else ""
        return {"ok": False, "error": f"HTTP {exc.code} {snippet}".strip()}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {"ok": False, "error": f"返回不是 JSON：{exc}"}
    if not isinstance(data, dict):
        return {"ok": False, "error": "返回结构不认识"}

    priority = data.get("priority") or {}
    subscription = data.get("subscription") or {}
    perks = subscription.get("perks") or {}
    usage = subscription.get("usage") or {}
    steps = subscription.get("trainingStepsLeft") or {}

    def as_int(value, default=0):
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    tier = as_int(subscription.get("tier"), -1)
    anlas = _pick_anlas(data)
    if anlas is None:
        anlas = _fetch_subscription_anlas(base_url, token, timeout)
    return {
        "ok": True,
        "tier": tier,
        "tier_label": TIER_LABELS.get(tier, f"未知档位 {tier}"),
        "active": bool(subscription.get("active")),
        # maxPriorityActions 是「快速生成次数」，不是 Anlas。上限耗尽后只是降速，
        # 不扣钱，所以它和钱包是两码事，字段分开存。
        "priority": as_int(priority.get("maxPriorityActions")),
        "priority_max": as_int(perks.get("maxPriorityActions")),
        "anlas": anlas,
        "refill_at": as_int(priority.get("nextRefillAt")),
        "expires_at": as_int(subscription.get("expiresAt")),
        "usage_percent": as_int(usage.get("percent"), -1),
        "is_negative": bool(usage.get("isNegative")),
        "steps_left": as_int(steps.get("fixedTrainingStepsLeft")),
        "steps_purchased": as_int(steps.get("purchasedTrainingSteps")),
    }


def format_account(account: dict) -> str:
    """把 fetch_account 的结果压成两行给人看的话。

    第一行是钱（Anlas，挖不到时退回快速生成次数），第二行是身份（档位 / 到期 / 训练步数）。
    前端按 ``\\n`` 拆行画在节点底部，行数是固定的，所以这里即使某几项缺失也要保持两行。
    """
    if not account or not account.get("ok"):
        return "余额：读取失败（" + str((account or {}).get("error") or "未知原因") + "）"

    # 第一行放钱。Anlas 才是要花钱买的东西，快速生成次数只是限速用的通行证。
    if account.get("anlas") is not None:
        head = f"Anlas {account['anlas']}"
    else:
        head = f"快速生成 {account.get('priority', 0)}"
        cap = account.get("priority_max") or 0
        if cap:
            head += f" / {cap}"
    if account.get("usage_percent", -1) >= 0:
        head += f" · 配额剩余 {account['usage_percent']}%"
    if account.get("is_negative"):
        head += " · 已透支"

    tail = [account["tier_label"] + ("" if account.get("active") else "（已过期）")]
    if account.get("expires_at"):
        import datetime

        expired = datetime.datetime.fromtimestamp(account["expires_at"]).strftime("%Y-%m-%d")
        tail.append(f"到期 {expired}")
    if account.get("steps_left"):
        tail.append(f"训练步数 {account['steps_left']}")
    return head + "\n" + " · ".join(tail)


# ------------------------------------------------------------------ 解包


def extract_zip_pngs(data: bytes) -> list[bytes]:
    """从 ZIP 里按顺序取出所有图片 entry。"""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        head = data[:120].decode("utf-8", "replace")
        raise NaiError(
            "M8-NAI-005",
            detail=f"响应前 120 字节：{head!r}",
        ) from exc

    images: list[bytes] = []
    with archive:
        for name in archive.namelist():
            if name.endswith("/"):
                continue
            if not name.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                continue
            images.append(archive.read(name))

    if not images:
        raise NaiError("M8-NAI-006", detail=f"ZIP 里只有这些条目：{archive.namelist()[:8]}")
    return images


def _frame_image_bytes(value) -> bytes | None:
    """final 事件里的 image 可能是 bytes，也可能是 base64 字符串。"""
    import base64

    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    if isinstance(value, str):
        try:
            return base64.b64decode(value, validate=False)
        except (ValueError, TypeError):
            return None
    return None


def parse_stream_pngs(data: bytes) -> list[bytes]:
    """从流式响应里取出所有最终图。

    ``/ai/generate-image-stream`` **实测返回 SSE**（``data: {...}`` 文本行），
    不是 4 字节长度前缀的 MessagePack 帧 —— 第三方 SDK 的代码写的是 msgpack，
    跟线上行为对不上（2026-11 连跑五次都是 SSE）。所以这里先按 SSE 解，
    解不出来再按 msgpack 帧兜底，两条都不行才报错并带出头部字节。
    """
    images: list[bytes] = []
    saw_stream = False

    # SSE：线上实际格式
    text = data.decode("utf-8", "replace")
    if "event_type" in text or text.lstrip().startswith("data:"):
        saw_stream = True
        for line in text.splitlines():
            line = line.strip()
            if not line.startswith("data:"):
                continue
            chunk = line[5:].strip()
            if not chunk or chunk == "[DONE]":
                continue
            try:
                event = json.loads(chunk)
            except json.JSONDecodeError:
                continue
            if not isinstance(event, dict):
                continue
            kind = str(event.get("event_type") or "")
            if kind == "final":
                payload = _frame_image_bytes(event.get("image"))
                if payload:
                    images.append(payload)
            elif kind == "error":
                raise NaiError(
                    "M8-NAI-014",
                    detail=str(event.get("message") or "服务端在流里回了 error 事件"),
                )
        if images:
            return images

    # msgpack 长度前缀帧：SDK 里的写法，留作兜底
    if msgpack_lite.looks_like_frames(data):
        saw_stream = True
        for frame in msgpack_lite.iter_frames(data):
            if not isinstance(frame, dict):
                continue
            kind = str(frame.get("event_type") or "")
            if kind == "final":
                payload = _frame_image_bytes(frame.get("image"))
                if payload:
                    images.append(payload)
            elif kind == "error":
                raise NaiError(
                    "M8-NAI-014",
                    detail=str(frame.get("message") or "服务端在流里回了 error 事件"),
                )
        if images:
            return images

    head = data[:64].hex(" ")
    if saw_stream:
        # 流认出来了，就是没有 final —— 服务端在推流但没给成品图
        raise NaiError(
            "M8-NAI-006",
            detail=f"流里没有 final 帧（可能只推了中间帧），响应长度 {len(data)}，前 64 字节：{head}",
        )
    raise NaiError(
        "M8-NAI-007",
        detail=f"响应长度 {len(data)}，前 64 字节（hex）：{head}",
    )


# ------------------------------------------------------------------ 对外接口


def generate(
    base_url: str,
    token: str,
    body: dict,
    model_is_v5: bool,
    timeout: int = DEFAULT_TIMEOUT,
) -> list[bytes]:
    """发一次生图请求，返回 PNG 字节列表（n_samples 大于 1 时有多张）。"""
    base = base_url.rstrip("/")

    if model_is_v5:
        url = base + GENERATE_STREAM_PATH
        log(f"POST {url}（V5 流式）")
        raw = _post(url, token, body, timeout)
        images = parse_stream_pngs(raw)
        log(f"流式返回 {len(images)} 张")
        return images

    url = base + GENERATE_PATH
    log(f"POST {url}")
    raw = _post(url, token, body, timeout)
    images = extract_zip_pngs(raw)
    log(f"ZIP 返回 {len(images)} 张")
    return images


def encode_vibe(
    base_url: str,
    token: str,
    png_bytes: bytes,
    model_id: str,
    information_extracted: float,
    timeout: int = DEFAULT_TIMEOUT,
) -> bytes:
    """把参考图编码成 Vibe。V4 系模型要求先编码再发送。"""
    import base64

    url = base_url.rstrip("/") + ENCODE_VIBE_PATH
    body = {
        "image": base64.b64encode(png_bytes).decode("ascii"),
        "information_extracted": float(information_extracted),
        "model": model_id,
    }
    log(f"POST {url}（encode-vibe，模型 {model_id}）")
    return _post(url, token, body, timeout)
