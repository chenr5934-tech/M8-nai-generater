"""NovelAI 的模型表、采样器表、质量词与 UC 预设。

数据来源（不是猜的，逐条对得上）：

- 官方前端 bundle 逆向出的字段表（V5 协议、effort、ucPresetId 等）
- 第三方 SDK ``@7xrk/novelai-api`` 的 ``src/high_level/consts.ts``（模型 ID 全集、
  采样器、尺寸预设、质量词、UC 预设原文）
- 某个第三方 NovelAI 启动器（Flutter 构建，Dart AOT 镜像）里的字符串常量
  （director_reference 字段族、参考图上限、Anlas 计费提示）

凡是"官方没抓到、按同族类推"的地方都写了 TODO，改的时候知道自己在改什么。
"""

from __future__ import annotations

from dataclasses import dataclass, field

DEFAULT_BASE_URL = "https://image.novelai.net"
GENERATE_PATH = "/ai/generate-image"
GENERATE_STREAM_PATH = "/ai/generate-image-stream"
ENCODE_VIBE_PATH = "/ai/encode-vibe"

# 账户信息（Anlas 余额 / 套餐 / 到期）也在 image.novelai.net 上。
# api.novelai.net 的同名端点会回 400「Please refresh NovelAI.net」，实测如此。
ACCOUNT_PATH = "/user/data"
SUBSCRIPTION_PATH = "/user/subscription"

MAX_SIDE = 2048
MAX_AREA_NOTE = "1536x2048 是模型上限"
MAX_PIXELS = 1536 * 2048
MIN_SIDE = 64
SIDE_STEP = 64

MAX_STYLE_REFS = 16
MAX_PRECISE_REFS = 4

# ------------------------------------------------------------------ 采样与前缀

SAMPLERS: tuple[str, ...] = (
    "k_euler",
    "k_euler_ancestral",
    "k_dpmpp_2s_ancestral",
    "k_dpmpp_2m_sde",
    "k_dpmpp_2m",
)

NOISE_SCHEDULES: tuple[str, ...] = (
    "native",
    "karras",
    "exponential",
    "polyexponential",
)

UC_PRESETS: tuple[str, ...] = ("heavy", "light", "humanFocus", "furryFocus", "none")

UC_PRESET_LABELS: dict[str, str] = {
    "heavy": "heavy（最严）",
    "light": "light（轻）",
    "humanFocus": "humanFocus（人物优先）",
    "furryFocus": "furryFocus（兽人优先）",
    "none": "none（不加）",
}

SIZE_PRESETS: dict[str, tuple[int, int]] = {
    "竖版 832×1216": (832, 1216),
    "横版 1216×832": (1216, 832),
    "方版 1024×1024": (1024, 1024),
    "大竖 1024×1536": (1024, 1536),
    "大横 1536×1024": (1536, 1024),
    "大方 1472×1472": (1472, 1472),
    "壁纸竖 1088×1920": (1088, 1920),
    "壁纸横 1920×1088": (1920, 1088),
    "小竖 512×768": (512, 768),
    "小横 768×512": (768, 512),
    "小方 640×640": (640, 640),
    "自定义（用下面的宽高）": (0, 0),
}

# ------------------------------------------------------------------ UC 预设原文

_UC_V3_ANIME: dict[str, str] = {
    "heavy": "lowres, {bad}, error, fewer, extra, missing, worst quality, jpeg artifacts, bad quality, watermark, unfinished, displeasing, chromatic aberration, signature, extra digits, artistic error, username, scan, [abstract],",
    "light": "lowres, jpeg artifacts, worst quality, watermark, blurry, very displeasing,",
    "humanFocus": "lowres, {bad}, error, fewer, extra, missing, worst quality, jpeg artifacts, bad quality, watermark, unfinished, displeasing, chromatic aberration, signature, extra digits, artistic error, username, scan, [abstract], bad anatomy, bad hands, @_@, mismatched pupils, heart-shaped pupils, glowing eyes,",
    "none": "lowres,",
}

_UC_V3_FURRY: dict[str, str] = {
    "heavy": "{{worst quality}}, [displeasing], {unusual pupils}, guide lines, {{unfinished}}, {bad}, url, artist name, {{tall image}}, mosaic, {sketch page}, comic panel, impact (font), [dated], {logo}, ych, {what}, {where is your god now}, {distorted text}, repeated text, {floating head}, {1994}, {widescreen}, absolutely everyone, sequence, {compression artifacts}, hard translated, {cropped}, {commissioner name}, unknown text, high contrast,",
    "light": "{worst quality}, guide lines, unfinished, bad, url, tall image, widescreen, compression artifacts, unknown text,",
    "none": "lowres",
}

_UC_V4_CURATED: dict[str, str] = {
    "heavy": "blurry, lowres, error, film grain, scan artifacts, worst quality, bad quality, jpeg artifacts, very displeasing, chromatic aberration, logo, dated, signature, multiple views, gigantic breasts, white blank page, blank page,",
    "light": "blurry, lowres, error, worst quality, bad quality, jpeg artifacts, very displeasing, logo, dated, signature, white blank page, blank page,",
    "none": "",
}

_UC_V4_FULL: dict[str, str] = {
    "heavy": "blurry, lowres, error, film grain, scan artifacts, worst quality, bad quality, jpeg artifacts, very displeasing, chromatic aberration, multiple views, logo, too many watermarks, white blank page, blank page,",
    "light": "blurry, lowres, error, worst quality, bad quality, jpeg artifacts, very displeasing, white blank page, blank page,",
    "none": "",
}

_UC_V45_CURATED: dict[str, str] = {
    "heavy": "blurry, lowres, upscaled, artistic error, film grain, scan artifacts, worst quality, bad quality, jpeg artifacts, very displeasing, chromatic aberration, halftone, multiple views, logo, too many watermarks, negative space, blank page,",
    "light": "blurry, lowres, upscaled, artistic error, scan artifacts, jpeg artifacts, logo, too many watermarks, negative space, blank page,",
    "humanFocus": "blurry, lowres, upscaled, artistic error, film grain, scan artifacts, bad anatomy, bad hands, worst quality, bad quality, jpeg artifacts, very displeasing, chromatic aberration, halftone, multiple views, logo, too many watermarks, @_@, mismatched pupils, glowing eyes, negative space, blank page,",
    "none": "",
}

_UC_V45_FULL: dict[str, str] = {
    "heavy": "lowres, artistic error, film grain, scan artifacts, worst quality, bad quality, jpeg artifacts, very displeasing, chromatic aberration, dithering, halftone, screentone, multiple views, logo, too many watermarks, negative space, blank page,",
    "light": "lowres, artistic error, scan artifacts, worst quality, bad quality, jpeg artifacts, multiple views, very displeasing, too many watermarks, negative space, blank page,",
    "furryFocus": "{worst quality}, distracting watermark, unfinished, bad quality, {widescreen}, upscale, {sequence}, {{grandfathered content}}, blurred foreground, chromatic aberration, sketch, everyone, [sketch background], simple, [flat colors], ych (character), outline, multiple scenes, [[horror (theme)]], comic,",
    "humanFocus": "lowres, artistic error, film grain, scan artifacts, worst quality, bad quality, jpeg artifacts, very displeasing, chromatic aberration, dithering, halftone, screentone, multiple views, logo, too many watermarks, negative space, blank page, @_@, mismatched pupils, glowing eyes, bad anatomy,",
    "none": "",
}

# V5 只抓到 heavy 与 none，其余三个按 heavy 回落（SDK 源码同样只收录这两项）
_UC_V5: dict[str, str] = {
    "heavy": "lowres, artistic error, film grain, scan artifacts, worst quality, bad quality, jpeg artifacts, very displeasing, chromatic aberration, dithering, halftone, screentone, multiple views, logo, too many watermarks, negative space, blank page",
    "none": "",
}

# ------------------------------------------------------------------ 模型表


@dataclass(frozen=True)
class ModelSpec:
    """一个模型的全部行为差异。构造请求体的每个分支都读这里，不在别处写 if 模型。"""

    id: str
    label: str
    family: str  # v3 / v3-furry / v4 / v4.5 / v5
    is_v4x: bool  # 需要 v4_prompt / characterPrompts 那一套
    is_v5: bool
    is_medium: bool  # Medium effort 蒸馏模型，锁定采样参数
    is_inpaint: bool
    quality_suffix: str  # qualityToggle 打开时追加到正向末尾
    uc_presets: dict[str, str] = field(default_factory=dict)
    vibe: str = "none"  # none / image（v3 直接传图）/ encoded（v4 系先 encode-vibe）
    precise_ref: bool = False

    @property
    def display(self) -> str:
        """下拉里显示的全文，也是前端回传的值。"""
        return f"{self.label}  ·  {self.id}"


_Q = "quality"

_MODELS: list[ModelSpec] = [
    # ---- V5
    ModelSpec(
        id="nai-diffusion-5-full",
        label="V5 Full",
        family="v5",
        is_v4x=True,
        is_v5=True,
        is_medium=False,
        is_inpaint=False,
        quality_suffix=", very aesthetic, masterpiece, no text",
        uc_presets=_UC_V5,
    ),
    ModelSpec(
        id="nai-diffusion-5-full-medium",
        label="V5 Full（Medium 档 · 省钱）",
        family="v5",
        is_v4x=True,
        is_v5=True,
        is_medium=True,
        is_inpaint=False,
        quality_suffix=", very aesthetic, masterpiece, no text",
        uc_presets=_UC_V5,
    ),
    ModelSpec(
        id="nai-diffusion-5-curated",
        label="V5 Curated",
        family="v5",
        is_v4x=True,
        is_v5=True,
        is_medium=False,
        is_inpaint=False,
        quality_suffix=", very aesthetic, masterpiece, no text",
        uc_presets=_UC_V5,
    ),
    ModelSpec(
        id="nai-diffusion-5-full-inpainting",
        label="V5 Full（局部重绘）",
        family="v5",
        is_v4x=True,
        is_v5=True,
        is_medium=False,
        is_inpaint=True,
        quality_suffix=", very aesthetic, masterpiece, no text",
        uc_presets=_UC_V5,
    ),
    ModelSpec(
        id="nai-diffusion-5-full-medium-inpainting",
        label="V5 Full Medium（局部重绘）",
        family="v5",
        is_v4x=True,
        is_v5=True,
        is_medium=True,
        is_inpaint=True,
        quality_suffix=", very aesthetic, masterpiece, no text",
        uc_presets=_UC_V5,
    ),
    # ---- V4.5
    ModelSpec(
        id="nai-diffusion-4-5-full",
        label="V4.5 Full",
        family="v4.5",
        is_v4x=True,
        is_v5=False,
        is_medium=False,
        is_inpaint=False,
        quality_suffix=", very aesthetic, masterpiece, no text",
        uc_presets=_UC_V45_FULL,
        vibe="encoded",
        precise_ref=True,
    ),
    ModelSpec(
        id="nai-diffusion-4-5-curated",
        label="V4.5 Curated",
        family="v4.5",
        is_v4x=True,
        is_v5=False,
        is_medium=False,
        is_inpaint=False,
        quality_suffix=", very aesthetic, masterpiece, no text, -0.8::feet::, rating:general",
        uc_presets=_UC_V45_CURATED,
        vibe="encoded",
        precise_ref=True,
    ),
    ModelSpec(
        id="nai-diffusion-4-5-full-inpainting",
        label="V4.5 Full（局部重绘）",
        family="v4.5",
        is_v4x=True,
        is_v5=False,
        is_medium=False,
        is_inpaint=True,
        quality_suffix=", very aesthetic, masterpiece, no text",
        uc_presets=_UC_V45_FULL,
        vibe="encoded",
    ),
    ModelSpec(
        id="nai-diffusion-4-5-curated-inpainting",
        label="V4.5 Curated（局部重绘）",
        family="v4.5",
        is_v4x=True,
        is_v5=False,
        is_medium=False,
        is_inpaint=True,
        quality_suffix=", very aesthetic, masterpiece, no text, -0.8::feet::, rating:general",
        uc_presets=_UC_V45_CURATED,
        vibe="encoded",
    ),
    # ---- V4
    ModelSpec(
        id="nai-diffusion-4-full",
        label="V4 Full",
        family="v4",
        is_v4x=True,
        is_v5=False,
        is_medium=False,
        is_inpaint=False,
        quality_suffix=", no text, best quality, very aesthetic, absurdres",
        uc_presets=_UC_V4_FULL,
        vibe="encoded",
    ),
    ModelSpec(
        id="nai-diffusion-4-curated-preview",
        label="V4 Curated（预览）",
        family="v4",
        is_v4x=True,
        is_v5=False,
        is_medium=False,
        is_inpaint=False,
        quality_suffix=", rating:general, best quality, very aesthetic, absurdres",
        uc_presets=_UC_V4_CURATED,
        vibe="encoded",
    ),
    ModelSpec(
        id="nai-diffusion-4-full-inpainting",
        label="V4 Full（局部重绘）",
        family="v4",
        is_v4x=True,
        is_v5=False,
        is_medium=False,
        is_inpaint=True,
        quality_suffix=", no text, best quality, very aesthetic, absurdres",
        uc_presets=_UC_V4_FULL,
        vibe="encoded",
    ),
    ModelSpec(
        id="nai-diffusion-4-curated-inpainting",
        label="V4 Curated（局部重绘）",
        family="v4",
        is_v4x=True,
        is_v5=False,
        is_medium=False,
        is_inpaint=True,
        quality_suffix=", rating:general, best quality, very aesthetic, absurdres",
        uc_presets=_UC_V4_CURATED,
        vibe="encoded",
    ),
    # ---- V3
    ModelSpec(
        id="nai-diffusion-3",
        label="V3 Anime",
        family="v3",
        is_v4x=False,
        is_v5=False,
        is_medium=False,
        is_inpaint=False,
        quality_suffix=", best quality, amazing quality, very aesthetic, absurdres",
        uc_presets=_UC_V3_ANIME,
        vibe="image",
    ),
    ModelSpec(
        id="nai-diffusion-3-inpainting",
        label="V3 Anime（局部重绘）",
        family="v3",
        is_v4x=False,
        is_v5=False,
        is_medium=False,
        is_inpaint=True,
        quality_suffix=", best quality, amazing quality, very aesthetic, absurdres",
        uc_presets=_UC_V3_ANIME,
        vibe="image",
    ),
    ModelSpec(
        id="nai-diffusion-furry-3",
        label="V3 Furry",
        family="v3-furry",
        is_v4x=False,
        is_v5=False,
        is_medium=False,
        is_inpaint=False,
        quality_suffix=", {best quality}, {amazing quality}",
        uc_presets=_UC_V3_FURRY,
        vibe="image",
    ),
    ModelSpec(
        id="nai-diffusion-furry-3-inpainting",
        label="V3 Furry（局部重绘）",
        family="v3-furry",
        is_v4x=False,
        is_v5=False,
        is_medium=False,
        is_inpaint=True,
        quality_suffix=", {best quality}, {amazing quality}",
        uc_presets=_UC_V3_FURRY,
        vibe="image",
    ),
]

_BY_ID: dict[str, ModelSpec] = {m.id: m for m in _MODELS}
_BY_DISPLAY: dict[str, ModelSpec] = {m.display: m for m in _MODELS}

MODEL_CHOICES: list[str] = [m.display for m in _MODELS if not m.is_inpaint]

# 局部重绘版本仍然保留在 _MODELS 里（旧工作流可能还存着它的 ID，spec_of 要能认出来），
# 但不进下拉：本插件只会发 action=generate，没有 mask 也没有 infill，
# 摆出来就是让人白撞一次 500。
INPAINT_CHOICES: list[str] = [m.display for m in _MODELS if m.is_inpaint]


def spec_of(value: str) -> ModelSpec:
    """下拉值、裸模型 ID、显示名都能认；认不出抛 NaiError 而不是瞎猜一个。"""
    from .errors import NaiError

    raw = (value or "").strip()
    if raw in _BY_DISPLAY:
        return _BY_DISPLAY[raw]
    if raw in _BY_ID:
        return _BY_ID[raw]
    # 兼容 "V5 Full · nai-diffusion-5-full" 里 ID 被单独截出来的情况
    for model in _MODELS:
        if model.id in raw:
            return model
    raise NaiError("M8-NAI-009", message="认不出这个模型", detail=f"收到的值：{raw!r}")


def vibe_supported(model: ModelSpec) -> bool:
    """风格参考（Vibe）能不能用。V5 官方已取消。"""
    return model.vibe in ("image", "encoded")


def precise_supported(model: ModelSpec) -> bool:
    """精准参考只有 V4.5 的 curated / full 支持，重绘版也不算。"""
    return model.precise_ref


def any_reference_supported(model: ModelSpec) -> bool:
    return vibe_supported(model) or precise_supported(model)


def uc_text_for(model: ModelSpec, preset: str) -> str:
    """按模型取 UC 前缀。取不到就回落到 heavy，调用方负责打日志。"""
    table = model.uc_presets or _UC_V5
    return table.get(preset, "")


def uc_preset_available(model: ModelSpec, preset: str) -> bool:
    return preset in (model.uc_presets or {})
