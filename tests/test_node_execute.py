"""主节点 execute 端到端：除了网络，整条链路都跑一遍。

把 generate() 换成假货返回一张现画的 PNG，然后看节点能不能把它变成 ComfyUI
认识的 IMAGE 批次。这条测试能抓到的错：张量维度、批次拼接、参数透传、
以及"忘了把 PIL 图转成 tensor"这类只在实机才炸的问题。

跑法（在项目根）：

    <ComfyUI>/python/python.exe tests/test_node_execute.py
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _bootstrap import load_plugin  # noqa: E402

load_plugin()

from PIL import Image  # noqa: E402

from m8nai.core.nai_models import MODEL_CHOICES, spec_of  # noqa: E402
from m8nai.core.types import StyleRefBundle  # noqa: E402
from m8nai.nodes.nai_generater import node as main_node_module  # noqa: E402

FAILS: list[str] = []


def check(condition: bool, message: str) -> None:
    if condition:
        print(f"  ok   {message}")
    else:
        print(f"  FAIL {message}")
        FAILS.append(message)


def fake_png(width: int = 64, height: int = 96) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (200, 40, 40)).save(buffer, "PNG")
    return buffer.getvalue()


class FakeGenerate:
    """替身：记下被调用时收到的参数，回几张图。"""

    def __init__(self, images: int = 1, error: Exception | None = None) -> None:
        self.images = images
        self.error = error
        self.last: dict = {}

    def __call__(self, base_url, token, body, model_is_v5, timeout):  # noqa: PLR0913
        self.last = {
            "base_url": base_url,
            "token": token,
            "body": body,
            "model_is_v5": model_is_v5,
            "timeout": timeout,
        }
        if self.error:
            raise self.error
        return [fake_png() for _ in range(self.images)]


def run(node_kwargs: dict):
    """跑一次 execute，返回 (image, info)。

    节点现在返回 ``{"ui": {...}, "result": (image, info)}``，这里只取 result，
    需要看 ui 的地方用 run_full()。
    """
    return run_full(node_kwargs)["result"]


def run_full(node_kwargs: dict):
    node = main_node_module.M8NAIapiGenerater()
    base = {
        "token": "pst-test-token",
        "model": MODEL_CHOICES[0],
        "prompt": "1girl, solo",
        "negative_prompt": "",
        "size_preset": "竖版 832×1216",
        "width": 832,
        "height": 1216,
        "sampler": "k_euler_ancestral",
        "noise_schedule": "karras",
        "steps": 23,
        "cfg_scale": 7.0,
        "seed": 1234,
        "n_samples": 1,
        "quality_toggle": True,
        "uc_preset": "heavy",
    }
    base.update(node_kwargs)
    return node.execute(**base)


def main() -> int:
    # 余额查询要打真网络，测试里换成假货：它不该影响出图，也不该让测试连外网
    main_node_module.fetch_account = lambda base_url, token, timeout=15: {
        "ok": True,
        "anlas": 9032,
        "priority": 1234,
        "priority_max": 10000,
        "tier": 3,
        "tier_label": "Opus",
        "active": True,
        "expires_at": 1797048124,
        "is_negative": False,
        "steps_left": 9127,
    }

    print("[1] 单张出图")
    fake = FakeGenerate(images=1)
    main_node_module.generate = fake
    image, info = run({})
    check(hasattr(image, "shape"), "返回的是张量")
    check(image.shape[0] == 1, f"批次 1（实际 {image.shape[0]}）")
    check(image.shape[1:] == (96, 64, 3), f"高宽通道 = {tuple(image.shape[1:])}")
    check(bool(info), "info 有内容")
    check("pst-test-token" not in info, "info 里没有 token")

    print("[2] 多张出图")
    main_node_module.generate = FakeGenerate(images=3)
    image, _ = run({"n_samples": 3})
    check(image.shape[0] == 3, f"批次 3（实际 {image.shape[0]}）")

    print("[3] 尺寸预设覆盖手动填的宽高")
    main_node_module.generate = FakeGenerate()
    _image, _info = run({"size_preset": "方版 1024×1024", "width": 64, "height": 64})
    sent = main_node_module.generate.last["body"]["parameters"]
    check((sent["width"], sent["height"]) == (1024, 1024), f"实际发出 {sent['width']}x{sent['height']}")

    print("[4] 选「自定义」时才用手填的宽高")
    main_node_module.generate = FakeGenerate()
    _image, _info = run({"size_preset": "自定义（用下面的宽高）", "width": 768, "height": 512})
    sent = main_node_module.generate.last["body"]["parameters"]
    check((sent["width"], sent["height"]) == (768, 512), f"实际发出 {sent['width']}x{sent['height']}")

    print("[5] V5 走流式标记")
    v5_model = next(m for m in MODEL_CHOICES if "nai-diffusion-5-full" in m and "medium" not in m)
    main_node_module.generate = FakeGenerate()
    run({"model": v5_model})
    check(main_node_module.generate.last["model_is_v5"] is True, "model_is_v5 = True")
    check(
        main_node_module.generate.last["body"]["parameters"]["params_version"] == 4,
        "V5 请求体 params_version = 4",
    )

    print("[6] V5 接参考图被拦")
    from m8nai.core.nai_params import StyleRef  # noqa: PLC0415

    style = StyleRefBundle(items=[StyleRef(payload="QUJD", strength=0.6, information_extracted=1.0, pre_encoded=False)])
    try:
        run({"model": v5_model, "style_ref": style})
    except Exception as error:  # noqa: BLE001
        check(getattr(error, "code", "") == "M8-NAI-015", f"报 015（实际 {getattr(error, 'code', error)}）")
    else:
        check(False, "V5 + 风格参考应当被拦")

    print("[7] 网络异常被包成带码的错误")
    from m8nai.core.errors import NaiError  # noqa: PLC0415

    main_node_module.generate = FakeGenerate(error=TimeoutError("connection timed out"))
    try:
        run({})
    except NaiError as error:
        check(error.code == "M8-NAI-003", f"报 003（实际 {error.code}）")
        check("timed out" in (error.detail or ""), "detail 里保留了原始异常文本")
    else:
        check(False, "网络异常应当被包成 NaiError")

    print("[8] 没给 token 且服务端也没存")
    import m8nai.core.config as config_module  # noqa: PLC0415

    original = config_module.get_token
    config_module.get_token = lambda *_a, **_k: ""
    try:
        run({"token": ""})
    except NaiError as error:
        check(error.code == "M8-NAI-001", f"报 001（实际 {error.code}）")
    else:
        check(False, "没有密钥时应当报 001")
    finally:
        config_module.get_token = original

    print("[9] V4.5 的风格参考先走 encode-vibe")
    from m8nai.core.image_utils import b64  # noqa: PLC0415
    from m8nai.core.nai_params import StyleRef  # noqa: PLC0415

    v45 = next(m for m in MODEL_CHOICES if "nai-diffusion-4-5-full" in m)
    calls: list[dict] = []

    def fake_encode(base_url, token, png_bytes, model_id, information_extracted, timeout):  # noqa: PLR0913
        calls.append({"model": model_id, "size": len(png_bytes), "info": information_extracted})
        return b"VIBE-ENCODED"

    main_node_module.encode_vibe = fake_encode
    main_node_module.generate = FakeGenerate()
    run(
        {
            "model": v45,
            "style_ref": StyleRefBundle(
                items=[StyleRef(payload=b64(fake_png()), strength=0.6, information_extracted=0.9, pre_encoded=False)]
            ),
        }
    )
    sent = main_node_module.generate.last["body"]["parameters"]
    check(len(calls) == 1, f"encode-vibe 被调 1 次（实际 {len(calls)}）")
    check(calls and calls[0]["model"] == "nai-diffusion-4-5-full", "编码时带上了模型 id")
    check(
        sent.get("reference_image_multiple") == [b64(b"VIBE-ENCODED")],
        "发出去的是编码结果，不是原图",
    )
    check(
        "reference_information_extracted_multiple" not in sent,
        "V4 系不发 information_extracted 数组（已并入编码）",
    )

    print("[10] V3 的风格参考直接传图，不做编码")
    v3 = next(m for m in MODEL_CHOICES if m.endswith("nai-diffusion-3"))
    calls.clear()
    main_node_module.encode_vibe = fake_encode
    main_node_module.generate = FakeGenerate()
    run(
        {
            "model": v3,
            "style_ref": StyleRefBundle(
                items=[StyleRef(payload=b64(fake_png()), strength=0.7, information_extracted=0.5, pre_encoded=False)]
            ),
        }
    )
    sent = main_node_module.generate.last["body"]["parameters"]
    check(not calls, "V3 不调 encode-vibe")
    check(
        sent.get("reference_information_extracted_multiple") == [0.5],
        "V3 要发 information_extracted 数组",
    )

    print("[11] 余额写进 ui.nai_account")
    main_node_module.generate = FakeGenerate()
    out = run_full({})
    ui = out.get("ui") or {}
    check("nai_account" in ui, "返回里带 ui.nai_account")
    payload = (ui.get("nai_account") or [None])[0]
    check(isinstance(payload, dict), f"ui 里给的是结构化对象（实际 {type(payload).__name__}）")
    check(payload.get("ok") is True, "ok 为真")
    check(payload.get("anlas") == 9032, f"Anlas 余额原样带出（实际 {payload.get('anlas')!r}）")
    check(payload.get("tier_label") == "Opus", f"档位带出（实际 {payload.get('tier_label')!r}）")
    check(payload.get("priority") == 1234, f"快速生成次数带出（实际 {payload.get('priority')!r}）")
    check(payload.get("priority_max") == 10000, f"次数上限带出（实际 {payload.get('priority_max')!r}）")
    check(payload.get("expires_at") == 1797048124, "到期时间带出")
    line = payload.get("line") or ""
    check("Anlas 9032" in line and "Opus" in line, f"line 是拼好的文本（实际 {line!r}）")
    check(line in out["result"][1], "info 里也带同一段文本")

    print("[12] 余额读取失败不影响出图")
    main_node_module.fetch_account = lambda base_url, token, timeout=15: {"ok": False, "error": "HTTP 401"}
    main_node_module.generate = FakeGenerate()
    out = run_full({})
    check(hasattr(out["result"][0], "shape"), "还是出了图")
    payload = (out["ui"]["nai_account"] or [{}])[0]
    check(payload.get("ok") is False, "ui 里写明失败")
    check("读取失败" in (payload.get("line") or ""), f"line 也写明失败（实际 {payload.get('line')!r}）")

    print()
    if FAILS:
        print(f"失败 {len(FAILS)} 项")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
