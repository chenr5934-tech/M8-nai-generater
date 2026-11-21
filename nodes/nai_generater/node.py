"""M8 · NAI 生图（主节点）。

负责：把一组参数打成 NovelAI 的请求，发出去，把回来的 PNG 变成 ComfyUI 的 IMAGE。

不负责：本地采样、LoRA、任何离线生图。这里没有模型权重，全部计算都在
image.novelai.net 那边跑，本节点只是个带参数的 HTTP 客户端。

密钥处理：节点上的 token 留空时用服务端 ``data/credentials.json`` 里存的那份，
那份不会被写进工作流文件。填在节点上的 token 会随工作流一起保存到磁盘 —— 前端
已经把这个字段做成密码框并在提示里写清了，别在共享的工作流里填它。
"""

from __future__ import annotations

import base64
from dataclasses import replace

from ...core import config
from ...core.errors import NaiError
from ...core.image_utils import b64, batch_tensors, png_bytes_to_tensor
from ...core.log import log, warn
from ...core.nai_client import DEFAULT_TIMEOUT, encode_vibe, fetch_account, format_account, generate
from ...core.nai_models import (
    DEFAULT_BASE_URL,
    MODEL_CHOICES,
    NOISE_SCHEDULES,
    SAMPLERS,
    SIZE_PRESETS,
    UC_PRESETS,
    precise_supported,
    spec_of,
    vibe_supported,
)
from ...core.nai_params import GenerateRequest, build_body
from ...core.types import TYPE_PRECISE, TYPE_STYLE, as_precise_bundle, as_style_bundle

CUSTOM_SIZE = "自定义（用下面的宽高）"


class M8NAIapiGenerater:
    DESCRIPTION = "调用 NovelAI 官方接口生图（V3 / V4 / V4.5 / V5）"
    CATEGORY = "M8/NAI 云生图"

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "token": (
                    "STRING",
                    {
                        "default": "",
                        "multiline": False,
                        "tooltip": (
                            "NovelAI 的 Persistent API Token（pst- 开头）。"
                            "留空就用服务端 data/credentials.json 里存的那份 —— 推荐留空，"
                            "填在这里的值会跟着工作流一起存到磁盘"
                        ),
                    },
                ),
                "model": (
                    MODEL_CHOICES,
                    {
                        "default": MODEL_CHOICES[0],
                        "tooltip": (
                            "V5 走流式接口，V4.5 / V4 / V3 走 ZIP 接口。"
                            "V5 不支持风格参考与精准参考，选中后会自动关掉这两个输入口"
                        ),
                    },
                ),
                "prompt": (
                    "STRING",
                    {
                        "default": "",
                        "multiline": True,
                        "dynamicPrompts": True,
                        "tooltip": "正向提示词。逗号分隔的 danbooru 标签，也可以用 {} [] 调权重",
                    },
                ),
                "negative_prompt": (
                    "STRING",
                    {
                        "default": "",
                        "multiline": True,
                        "dynamicPrompts": True,
                        "tooltip": "负向提示词。UC 预设会自动加在这段前面",
                    },
                ),
                "size_preset": (
                    list(SIZE_PRESETS.keys()),
                    {
                        "default": list(SIZE_PRESETS.keys())[0],
                        "tooltip": "官方推荐尺寸。选「自定义」时才用下面的宽高",
                    },
                ),
                "width": (
                    "INT",
                    {
                        "default": 832,
                        "min": 64,
                        "max": 2048,
                        "step": 64,
                        "tooltip": "宽。必须是 64 的倍数，非 64 会被自动就近对齐",
                    },
                ),
                "height": (
                    "INT",
                    {
                        "default": 1216,
                        "min": 64,
                        "max": 2048,
                        "step": 64,
                        "tooltip": "高。必须是 64 的倍数。上限 1536x2048",
                    },
                ),
                "sampler": (
                    list(SAMPLERS),
                    {
                        "default": "k_euler_ancestral",
                        "tooltip": "官方只有这五种。Medium 档模型会锁定成 k_euler_ancestral",
                    },
                ),
                "noise_schedule": (
                    list(NOISE_SCHEDULES),
                    {
                        "default": "karras",
                        "tooltip": "V4 系不支持 native，选了会被自动换成 karras",
                    },
                ),
                "steps": (
                    "INT",
                    {
                        "default": 23,
                        "min": 1,
                        "max": 50,
                        "step": 1,
                        "tooltip": "采样步数。官方默认 23，Medium 档固定 14",
                    },
                ),
                "cfg_scale": (
                    "FLOAT",
                    {
                        "default": 7.0,
                        "min": 0.0,
                        "max": 10.0,
                        "step": 0.1,
                        "tooltip": "提示词引导强度（官方叫 scale / CFG）。越高越贴提示词，7 左右是常用值",
                    },
                ),
                "seed": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 4294967295,
                        "step": 1,
                        "control_after_generate": True,
                        "tooltip": "随机种子。点右边的 randomize 每次换一个",
                    },
                ),
                "n_samples": (
                    "INT",
                    {
                        "default": 1,
                        "min": 1,
                        "max": 4,
                        "step": 1,
                        "tooltip": "一次请求出几张。每张都算一次计费",
                    },
                ),
                "quality_toggle": (
                    "BOOLEAN",
                    {
                        "default": True,
                        "tooltip": "官方「添加质量标签」。打开会把该模型的质量词追加到正向末尾",
                    },
                ),
                "uc_preset": (
                    list(UC_PRESETS),
                    {
                        "default": "heavy",
                        "tooltip": (
                            "官方「 undesired content 预设 」。不同模型支持的子集不同，"
                            "取不到时会回落到 heavy 并在日志里说一声"
                        ),
                    },
                ),
            },
            "optional": {
                "style_ref": (
                    TYPE_STYLE,
                    {
                        "tooltip": "接「M8 · NAI 风格参考」。V5 模型不支持，选中 V5 时这个口会自动消失",
                    },
                ),
                "precise_ref": (
                    TYPE_PRECISE,
                    {
                        "tooltip": (
                            "接「M8 · NAI 精准参考」。只有 V4.5 Full / V4.5 Curated 支持，"
                            "且不能和风格参考或局部重绘同时用"
                        ),
                    },
                ),
                "cfg_rescale": (
                    "FLOAT",
                    {
                        "default": 0.0,
                        "min": 0.0,
                        "max": 1.0,
                        "step": 0.01,
                        "tooltip": "提示词引导重缩放。CFG 高时压一下过曝，0 就是不启用",
                    },
                ),
                "variety": (
                    "BOOLEAN",
                    {
                        "default": False,
                        "tooltip": "官方 variety+（skip_cfg_above_sigma=19）。V5 不支持，会被自动删掉",
                    },
                ),
                "decrisp": (
                    "BOOLEAN",
                    {
                        "default": False,
                        "tooltip": "官方 dynamic_thresholding。线条糊的时候可以打开",
                    },
                ),
                "smea": (
                    "BOOLEAN",
                    {
                        "default": False,
                        "tooltip": "官方 SMEA。只在 V3 系有效，V4 及以后固定关闭",
                    },
                ),
                "timeout": (
                    "INT",
                    {
                        "default": DEFAULT_TIMEOUT,
                        "min": 30,
                        "max": 900,
                        "step": 10,
                        "tooltip": "单次请求的超时秒数。大尺寸 + 多张要给它留够时间",
                    },
                ),
                "base_url": (
                    "STRING",
                    {
                        "default": DEFAULT_BASE_URL,
                        "multiline": False,
                        "tooltip": "接口地址。除非你清楚自己在做什么，否则别动它",
                    },
                ),
            },
        }

    RETURN_TYPES = ("IMAGE", "STRING")
    RETURN_NAMES = ("image", "info")
    FUNCTION = "execute"
    OUTPUT_NODE = False

    def execute(
        self,
        token,
        model,
        prompt,
        negative_prompt,
        size_preset,
        width,
        height,
        sampler,
        noise_schedule,
        steps,
        cfg_scale,
        seed,
        n_samples,
        quality_toggle,
        uc_preset,
        style_ref=None,
        precise_ref=None,
        cfg_rescale=0.0,
        variety=False,
        decrisp=False,
        smea=False,
        timeout=DEFAULT_TIMEOUT,
        base_url=DEFAULT_BASE_URL,
    ):
        spec = spec_of(model)

        # 下拉里已经不列局部重绘版本了，但旧工作流可能还存着它的 ID。
        # 本节点只会发 action=generate，没有 mask / infill，发出去必然 500。
        if spec.is_inpaint:
            raise NaiError(
                "M8-NAI-009",
                message=f"{spec.label} 是局部重绘版本，不能做普通生图",
                hint="模型下拉里换一个不带「（局部重绘）」的版本；这个模型要配 mask 才能用",
            )

        # 选了预设就以预设为准；两个尺寸框留给「自定义」用
        if size_preset in SIZE_PRESETS and size_preset != CUSTOM_SIZE:
            preset_w, preset_h = SIZE_PRESETS[size_preset]
            if (preset_w, preset_h) != (0, 0):
                width, height = preset_w, preset_h

        base_url = (base_url or DEFAULT_BASE_URL).strip() or DEFAULT_BASE_URL
        api_token = config.resolve_token(token, base_url)

        style_bundle = as_style_bundle(style_ref)
        precise_bundle = as_precise_bundle(precise_ref)

        if spec.is_v5 and (len(style_bundle) or len(precise_bundle)):
            raise NaiError(
                "M8-NAI-015",
                message=f"{spec.label} 不支持参考图",
                hint="换 V4.5 或更早的模型，或者把参考节点的连线断开再跑",
            )

        # 下面三条互斥 / 白名单检查必须在 encode-vibe 之前：编码每张都扣 Anlas，
        # 等 build_body 再发现撞车，钱已经花掉了。
        if len(style_bundle) and len(precise_bundle):
            raise NaiError(
                "M8-NAI-009",
                message="精准参考不能和风格参考同时用",
                hint="断开其中一条线：官方这两套参考机制互斥；"
                "正常情况下接上其中一个，另一个的输入口就会从节点上消失，"
                "两个都在说明是旧工作流存的连线",
            )
        if len(precise_bundle) and not precise_supported(spec):
            raise NaiError(
                "M8-NAI-009",
                message="这个模型不支持精准参考",
                hint="精准参考只支持 V4.5 的 curated 与 full；inpaint 版本也不行",
            )
        if len(style_bundle) and not vibe_supported(spec):
            raise NaiError(
                "M8-NAI-009",
                message="这个模型不支持风格参考",
                hint="风格参考支持 V3 / V4 / V4.5 全系，唯独 V5 没有这个接口",
            )

        # V4 系（family = v4 / v4.5）不收原始参考图，必须先 POST /ai/encode-vibe
        # 把它换成官方的 Vibe 编码再发。每张多一次请求，也多扣一次 Anlas —— 这是
        # 官方客户端的做法，绕不开。
        style_items = list(style_bundle.items)
        if spec.vibe == "encoded":
            converted = []
            for item in style_items:
                if item.pre_encoded:
                    converted.append(item)
                    continue
                raw = base64.b64decode(item.payload)
                encoded = encode_vibe(
                    base_url=base_url,
                    token=api_token,
                    png_bytes=raw,
                    model_id=spec.id,
                    information_extracted=item.information_extracted,
                    timeout=int(timeout),
                )
                converted.append(replace(item, payload=b64(encoded), pre_encoded=True))
            if len(converted) != len([i for i in converted if i.pre_encoded]):
                warn("有参考图没能完成预编码，请求可能被服务端拒绝")
            style_items = converted
            if converted:
                log(f"{spec.label} 要求预编码：{len(converted)} 张参考图已走 encode-vibe")

        request = GenerateRequest(
            prompt=prompt,
            negative_prompt=negative_prompt,
            model=spec,
            width=int(width),
            height=int(height),
            sampler=sampler,
            noise_schedule=noise_schedule,
            steps=int(steps),
            scale=float(cfg_scale),
            seed=int(seed),
            n_samples=int(n_samples),
            quality_toggle=bool(quality_toggle),
            uc_preset=uc_preset,
            cfg_rescale=float(cfg_rescale),
            decrisp=bool(decrisp),
            variety=bool(variety),
            smea=bool(smea),
            style_refs=style_items,
            precise_refs=list(precise_bundle.items),
        )

        body, notes = build_body(request)
        for note in notes:
            warn(note)

        log(
            f"生图：{spec.label} {body['parameters']['width']}x{body['parameters']['height']} "
            f"steps={body['parameters']['steps']} cfg={body['parameters']['scale']} "
            f"seed={body['parameters']['seed']} n={body['parameters']['n_samples']}"
        )
        if style_bundle:
            log(f"风格参考 {len(style_bundle)} 张")
        if precise_bundle:
            log(f"精准参考 {len(precise_bundle)} 张")

        try:
            png_list = generate(
                base_url=base_url,
                token=api_token,
                body=body,
                model_is_v5=spec.is_v5,
                timeout=int(timeout),
            )
        except NaiError:
            raise
        except Exception as exc:  # noqa: BLE001 - 兜底，别让 ComfyUI 只看到 traceback
            raise NaiError("M8-NAI-003", detail=f"{type(exc).__name__}: {exc}") from exc

        tensors = [png_bytes_to_tensor(png) for png in png_list]
        image = batch_tensors(tensors)

        info_lines = [
            f"模型 {spec.id}",
            f"尺寸 {body['parameters']['width']}x{body['parameters']['height']}",
            f"采样器 {body['parameters']['sampler']} / {body['parameters']['noise_schedule']}",
            f"步数 {body['parameters']['steps']} · CFG {body['parameters']['scale']} · 种子 {body['parameters']['seed']}",
            f"出图 {len(png_list)} 张",
        ]
        if notes:
            info_lines.append("注意：" + "；".join(notes))

        # 余额：每次跑完刷新一次。查不到只写一行说明，不影响出图。
        # ui 里给结构化的那份（前端画面板要用到档位/额度/到期分开摆），
        # info 里给拼好的文本（用户点开节点输出的文本能看到）。
        account = fetch_account(base_url, api_token, timeout=15)
        account_line = format_account(account)
        info_lines.append(account_line)
        account_payload = dict(account)
        account_payload["line"] = account_line

        info = "\n".join(info_lines)

        log(info.replace("\n", " | "))
        return {"ui": {"nai_account": [account_payload]}, "result": (image, info)}
