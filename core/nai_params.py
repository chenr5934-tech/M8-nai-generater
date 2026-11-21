"""把节点上的参数拼成 NovelAI 的请求体。

这个文件是整个插件里最需要小心的地方 —— 每个分支都对应服务端的一个真实要求，
少一个字段就 500，多一个字段在某些模型上会被拒。所有判断都写成对
``ModelSpec`` 的属性读，不在这里写 ``if model == "nai-..."``。

流程与官方客户端的顺序保持一致：

1. 正向拼质量词，负向拼 UC 前缀
2. 铺 parameters 基线
3. V4 系补 v4_prompt / v4_negative_prompt（缺了服务端直接 500）
4. 精准参考（director_reference 族）
5. 风格参考（reference_* 族）
6. V5 收尾：改 params_version、删掉 V5 不认的字段
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .errors import NaiError
from .nai_models import (
    MAX_PIXELS,
    MAX_PRECISE_REFS,
    MAX_STYLE_REFS,
    ModelSpec,
    precise_supported,
    uc_preset_available,
    uc_text_for,
    vibe_supported,
)

SKIP_CFG_ABOVE_SIGMA_VALUE = 19


@dataclass
class StyleRef:
    """一张风格参考图。``payload`` 是 base64 的 PNG；若 ``pre_encoded`` 为真，
    它是 encode-vibe 返回的编码字节（同样是 base64）。"""

    payload: str
    strength: float = 0.6
    information_extracted: float = 1.0
    pre_encoded: bool = False


@dataclass
class PreciseRef:
    payload: str  # base64 PNG
    mode: str = "character&style"  # character&style / style / character
    strength: float = 1.0
    fidelity: float = 1.0


@dataclass
class GenerateRequest:
    prompt: str
    negative_prompt: str = ""
    model: ModelSpec = None  # type: ignore[assignment]
    width: int = 832
    height: int = 1216
    sampler: str = "k_euler_ancestral"
    noise_schedule: str = "karras"
    steps: int = 23
    scale: float = 7.0
    seed: int = 0
    n_samples: int = 1
    quality_toggle: bool = True
    uc_preset: str = "heavy"
    cfg_rescale: float = 0.0
    decrisp: bool = False
    variety: bool = False
    smea: bool = False
    v4_legacy_conditioning: bool = False
    style_refs: list[StyleRef] = field(default_factory=list)
    precise_refs: list[PreciseRef] = field(default_factory=list)


def nearest64(value: int) -> int:
    """就近取 64 的倍数，最小 64。官方要求宽高必须是 64 的倍数。"""
    return max(64, int(round(int(value) / 64.0)) * 64)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def build_body(req: GenerateRequest) -> tuple[dict, list[str]]:
    """返回 (请求体, 提示列表)。提示列表里是「你设了什么但被忽略了」。"""
    notes: list[str] = []
    model = req.model
    if model is None:
        raise NaiError("M8-NAI-009", message="没有指定模型")

    # ---- 1. 提示词
    final_prompt = req.prompt or ""
    final_negative = req.negative_prompt or ""

    if req.quality_toggle:
        final_prompt += model.quality_suffix

    if req.uc_preset and req.uc_preset != "none":
        if uc_preset_available(model, req.uc_preset):
            final_negative = uc_text_for(model, req.uc_preset) + final_negative
        else:
            fallback = "heavy" if uc_preset_available(model, "heavy") else "none"
            notes.append(
                f"模型 {model.label} 没有 {req.uc_preset} 这套 UC 预设，已按 {fallback} 处理"
            )
            final_negative = uc_text_for(model, fallback) + final_negative

    width = nearest64(req.width)
    height = nearest64(req.height)
    if (width, height) != (req.width, req.height):
        notes.append(f"宽高已对齐到 64 的倍数：{req.width}x{req.height} -> {width}x{height}")

    # 官方按面积卡上限，不是单边。1536x2048 = 3145728 是最大那张的面积。
    if width * height > MAX_PIXELS:
        raise NaiError(
            "M8-NAI-008",
            message=f"尺寸太大：{width}x{height}",
            detail=f"像素数 {width * height} 超过官方上限 {MAX_PIXELS}（1536x2048）",
            hint="选小一档的尺寸预设，或者把宽高降到 1536x2048 以内",
        )

    steps = int(clamp(req.steps, 1, 50))
    scale = float(clamp(req.scale, 0.0, 10.0))
    n_samples = int(clamp(req.n_samples, 1, 4))

    # ---- 2. 基线
    parameters: dict = {
        "cfg_rescale": float(clamp(req.cfg_rescale, 0.0, 1.0)),
        "controlnet_strength": 1,
        "dynamic_thresholding": bool(req.decrisp),
        "skip_cfg_above_sigma": SKIP_CFG_ABOVE_SIGMA_VALUE if req.variety else None,
        "legacy": False,
        "legacy_uc": bool(req.v4_legacy_conditioning),
        "legacy_v3_extend": False,
        "n_samples": n_samples,
        "negative_prompt": final_negative,
        "params_version": 3,
        "noise_schedule": req.noise_schedule,
        "qualityToggle": bool(req.quality_toggle),
        "sampler": req.sampler,
        "scale": scale,
        "seed": int(clamp(req.seed, 0, 4294967295)),
        "autoSmea": bool(req.smea),
        "steps": steps,
        "width": width,
        "height": height,
    }

    # sm / sm_dyn 是 V3 那一代采样器的开关，V4 系起官方就不再发这两个字段了
    if not model.is_v4x:
        parameters["sm"] = bool(req.smea)
        parameters["sm_dyn"] = False

    body: dict = {
        "action": "generate",
        "input": final_prompt,
        "model": model.id,
        "parameters": parameters,
    }

    # ---- 3. V4 系
    if model.is_v4x:
        parameters["use_coords"] = False
        parameters["prefer_brownian"] = True
        parameters["deliberate_euler_ancestral_bug"] = False

        if parameters["noise_schedule"] == "native":
            parameters["noise_schedule"] = "karras"
            notes.append("V4 系不支持 native 噪声调度，已换成 karras")

        parameters["v4_negative_prompt"] = {
            "legacy_uc": bool(req.v4_legacy_conditioning),
            "caption": {"base_caption": final_negative, "char_captions": []},
        }
        parameters["v4_prompt"] = {
            "use_coords": False,
            "use_order": True,
            "caption": {"base_caption": final_prompt, "char_captions": []},
        }

    # ---- 4. 精准参考
    if req.precise_refs:
        # V5 先单独拦：它的整套参考字段都不存在了，报「模型不支持精准参考」会让人以为换个 V4.5 就行
        if model.is_v5:
            raise NaiError(
                "M8-NAI-015",
                detail=f"{model.label} 是 V5 模型；V5 的生成接口里已经没有 director_reference 这一组字段",
            )
        if not precise_supported(model):
            raise NaiError(
                "M8-NAI-009",
                message="这个模型不支持精准参考",
                detail=f"{model.label} 不在官方精准参考白名单里（只有 V4.5 Full 与 V4.5 Curated）",
            )
        if len(req.precise_refs) > MAX_PRECISE_REFS:
            raise NaiError("M8-NAI-011", detail=f"收到 {len(req.precise_refs)} 张，上限 {MAX_PRECISE_REFS}")
        if req.style_refs:
            raise NaiError(
                "M8-NAI-009",
                message="精准参考不能和风格参考同时用",
                detail="官方限制：Character Reference 与 Vibe Transfer 互斥，请只留一种",
            )
        if model.is_inpaint:
            raise NaiError(
                "M8-NAI-009",
                message="精准参考不能和局部重绘模型同时用",
                detail="官方限制：Character Reference 与 Inpainting 互斥",
            )

        descriptions, images, extracted, strengths, secondary = [], [], [], [], []
        for ref in req.precise_refs:
            descriptions.append(
                {
                    "caption": {"base_caption": ref.mode, "char_captions": []},
                    "legacy_uc": False,
                }
            )
            images.append(ref.payload)
            extracted.append(1)
            strengths.append(float(clamp(ref.strength, 0.0, 1.0)))
            secondary.append(float(clamp(ref.fidelity, 0.0, 1.0)))

        parameters["director_reference_descriptions"] = descriptions
        parameters["director_reference_images"] = images
        parameters["director_reference_information_extracted"] = extracted
        parameters["director_reference_strength_values"] = strengths
        parameters["director_reference_secondary_strength_values"] = secondary

    # ---- 5. 风格参考
    if req.style_refs:
        if model.is_v5:
            raise NaiError(
                "M8-NAI-015",
                detail=f"{model.label} 是 V5 模型；V5 的生成接口里已经没有 reference_image_multiple 这一组字段",
            )
        if not vibe_supported(model):
            raise NaiError(
                "M8-NAI-009",
                message="这个模型不支持风格参考",
                detail=f"{model.label} 不在官方 Vibe 白名单里",
            )
        if len(req.style_refs) > MAX_STYLE_REFS:
            raise NaiError("M8-NAI-011", detail=f"收到 {len(req.style_refs)} 张，上限 {MAX_STYLE_REFS}")

        parameters["reference_image_multiple"] = [ref.payload for ref in req.style_refs]
        parameters["reference_strength_multiple"] = [
            float(clamp(ref.strength, 0.0, 1.0)) for ref in req.style_refs
        ]
        # V4 系是先 encode-vibe 再传编码，官方在这条路上不发 information_extracted
        if model.vibe == "image":
            parameters["reference_information_extracted_multiple"] = [
                float(clamp(ref.information_extracted, 0.0, 1.0)) for ref in req.style_refs
            ]
        elif not all(ref.pre_encoded for ref in req.style_refs):
            notes.append("有风格参考图没有经过 encode-vibe 预编码：V4 系模型可能需要，失败时勾上「预编码」")

    # ---- 6. V5 收尾
    if model.is_v5:
        parameters["params_version"] = 4
        parameters["ucPresetId"] = req.uc_preset or "heavy"
        parameters["qualityPresetId"] = "standard"
        parameters["tag_hint_qt"] = 1
        parameters["tag_hint_uc_preset"] = 2
        parameters["normalize_reference_strength_multiple"] = True
        parameters["straight_alpha"] = True
        parameters["image_format"] = "png"
        parameters.setdefault("inpaintImg2ImgStrength", 1)
        parameters.setdefault("add_original_image", True)

        for dead in ("sm", "sm_dyn", "qualityToggle", "skip_cfg_above_sigma"):
            parameters.pop(dead, None)

        if model.is_medium:
            parameters.pop("cfg_rescale", None)
            if req.steps != 14 or req.sampler != "k_euler_ancestral":
                notes.append("Medium 档模型锁定步数 14 与采样器 k_euler_ancestral，你设的值会被服务端忽略")

    return body, notes
