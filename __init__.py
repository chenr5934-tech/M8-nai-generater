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

    # ---- 画师串组合：抽卡预览、赋权重、小词典存取 ----
    from .core import artist_mixer as mix

    def _fail(exc: NaiError, status: int = 400):
        return web.json_response(
            {"ok": False, "code": exc.code, "error": exc.message, "hint": exc.hint},
            status=status,
        )

    @routes.get("/m8_nai/artists/pools")
    async def _get_artist_pools(request):  # noqa: ARG001 - aiohttp 要求这个签名
        pools = {}
        for key, label in mix.MODE_LABELS.items():
            entry = {"label": label, "count": 0, "version": ""}
            try:
                entry["count"] = len(mix.load_pool(key))
                entry["version"] = mix.pool_version(key)
            except NaiError as exc:
                entry["error"] = exc.message
            pools[key] = entry
        return web.json_response({"ok": True, "pools": pools})

    @routes.get("/m8_nai/artists/presets")
    async def _get_artist_presets(request):
        name = request.query.get("name")
        if not name:
            return web.json_response({"ok": True, "presets": mix.list_presets()})
        try:
            text = mix.read_preset(name)
        except NaiError as exc:
            return _fail(exc, 404)
        return web.json_response({"ok": True, "name": name, "text": text})

    @routes.post("/m8_nai/artists/presets")
    async def _save_artist_preset(request):
        try:
            data = await request.json()
        except Exception:  # noqa: BLE001 - 前端传坏 JSON 不该 500
            return web.json_response({"ok": False, "error": "请求体不是 JSON"}, status=400)
        try:
            saved = mix.save_preset(str(data.get("name") or ""), str(data.get("text") or ""))
        except NaiError as exc:
            return _fail(exc)
        return web.json_response({"ok": True, "name": saved, "presets": mix.list_presets()})

    @routes.delete("/m8_nai/artists/presets")
    async def _delete_artist_preset(request):
        name = request.query.get("name")
        if not name:
            return web.json_response({"ok": False, "error": "缺 name 参数"}, status=400)
        try:
            removed = mix.delete_preset(name)
        except NaiError as exc:
            return _fail(exc, 404)
        return web.json_response({"ok": True, "name": removed, "presets": mix.list_presets()})

    @routes.post("/m8_nai/artists/roll")
    async def _roll_artists(request):
        """前端点「抽一版」时调。只算文本，不碰 NovelAI，不花钱。"""
        try:
            data = await request.json()
        except Exception:  # noqa: BLE001
            return web.json_response({"ok": False, "error": "请求体不是 JSON"}, status=400)

        key = mix.mode_key(str(data.get("mode") or ""))
        try:
            preset = str(data.get("preset") or "").strip()
            if data.get("use_custom"):
                pool = mix.parse_names(str(data.get("custom_names") or ""))
                source = f"小词典（{len(pool)} 名）"
            elif preset:
                pool = mix.parse_names(mix.read_preset(preset))
                source = f"预设 {preset}（{len(pool)} 名）"
            else:
                pool = mix.load_pool(key)
                source = f"{mix.MODE_LABELS[key]}（{len(pool)} 名）"

            if not pool:
                raise NaiError("M8-NAI-018", message="画师池是空的，没东西可抽")

            prompt, names = mix.roll(
                pool=pool,
                count_spec=data.get("count"),
                weight_mode=str(data.get("weight_mode") or "无权重"),
                weight_spec=data.get("weight_range"),
                seed=int(data.get("seed") or 0),
                weight_seed=int(data.get("weight_seed") or 0),
            )
        except NaiError as exc:
            return _fail(exc)
        except (TypeError, ValueError) as exc:
            return web.json_response(
                {"ok": False, "error": f"参数类型不对：{exc}"},
                status=400,
            )

        return web.json_response(
            {"ok": True, "prompt": prompt, "names": names, "source": source}
        )

    @routes.post("/m8_nai/artists/reweight")
    async def _reweight_artists(request):
        """对已有的一串重新随机权重，名字不动。"""
        try:
            data = await request.json()
        except Exception:  # noqa: BLE001
            return web.json_response({"ok": False, "error": "请求体不是 JSON"}, status=400)
        try:
            prompt = mix.reweight(
                str(data.get("prompt") or ""),
                weight_spec=data.get("weight_range"),
                seed=int(data.get("seed") or 0),
            )
        except NaiError as exc:
            return _fail(exc)
        except (TypeError, ValueError) as exc:
            return web.json_response(
                {"ok": False, "error": f"参数类型不对：{exc}"},
                status=400,
            )
        return web.json_response({"ok": True, "prompt": prompt})

    print(
        "[NAI] 接口已注册：/m8_nai/credentials、/m8_nai/account、"
        "/m8_nai/artists/{pools,roll,reweight,presets}",
        flush=True,
    )


_register_routes()
banner(__version__, len(NODE_CLASS_MAPPINGS))

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY", "__version__"]
