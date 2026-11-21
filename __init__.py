"""ComfyUI-M8-nai-generater —— NovelAI 云端生图节点。

三个节点：

- **M8 NAIapi generater**：接 NovelAI 官方接口生图（V3 / V4 / V4.5 / V5）
- **M8 · NAI 风格参考**：把参考图打包成 Vibe（风格参考）
- **M8 · NAI 精准参考**：把参考图打包成 director_reference（精准参考，仅 V4.5）

密钥只存在本机的 ``data/credentials.json``（权限 0600），不会被写进工作流文件。
节点上的 token 输入框留空时自动用服务端存的那份。
"""

from __future__ import annotations

from .core.errors import NaiError  # noqa: F401 - 让外部能 from 插件 import NaiError
from .core.log import banner

__version__ = "0.1.0-beta"

WEB_DIRECTORY = "./web/js"

try:
    from .nodes import NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS
except Exception as exc:  # noqa: BLE001 - 导入失败必须喊出来，否则节点凭空消失
    print(f"[NAI][ERROR] 节点导入失败：{type(exc).__name__}: {exc}", flush=True)
    raise


def _register_routes() -> None:
    """注册密钥与余额的小接口。

    密钥：读只回掩码，写只收 token —— 没有任何一条路能把明文 token 读出去。
    余额：用服务端存的那份 token 去问 NAI，前端只拿整理好的几个数字。
    """
    try:
        from aiohttp import web
        from server import PromptServer

        routes = PromptServer.instance.routes
    except Exception as exc:  # noqa: BLE001 - 没有 ComfyUI 宿主时（比如跑测试）跳过
        print(f"[NAI][WARN] 路由没注册上（{type(exc).__name__}: {exc}），前端的保存按钮会不可用", flush=True)
        return

    from .core import config
    from .core.nai_client import fetch_account, format_account

    @routes.get("/m8_nai/credentials")
    async def _get_credentials(request):  # noqa: ARG001 - aiohttp 要求这个签名
        return web.json_response({"ok": True, "masked": config.list_keys()})

    @routes.post("/m8_nai/credentials")
    async def _set_credentials(request):
        try:
            data = await request.json()
        except Exception:  # noqa: BLE001 - 前端传坏 JSON 不该 500
            return web.json_response({"ok": False, "error": "请求体不是 JSON"}, status=400)

        token = str(data.get("token") or "")
        base_url = str(data.get("base_url") or config.DEFAULT_BASE_URL)
        try:
            masked = config.set_token(token, base_url)
        except NaiError as exc:
            return web.json_response(
                {"ok": False, "error": exc.message, "hint": exc.hint},
                status=500,
            )
        return web.json_response({"ok": True, "masked": masked})

    @routes.get("/m8_nai/account")
    async def _get_account(request):
        token = config.get_token()
        if not token:
            return web.json_response(
                {"ok": False, "error": "服务端还没存 token"},
                status=200,
            )
        base_url = config.saved_base_url() or config.DEFAULT_BASE_URL
        data = fetch_account(base_url, token, timeout=10)
        data["line"] = format_account(data)
        return web.json_response(data)

    print("[NAI] 接口已注册：GET/POST /m8_nai/credentials、GET /m8_nai/account", flush=True)


_register_routes()
banner(__version__, len(NODE_CLASS_MAPPINGS))

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY", "__version__"]
