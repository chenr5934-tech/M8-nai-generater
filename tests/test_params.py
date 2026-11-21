"""请求体构造，逐条对着官方 SDK 的 generateImage.ts 断言。

这些断言就是"这份 payload 到底长什么样"的唯一凭据 —— 改 nai_params.py 时
只要这条测试还是绿的，发给 NovelAI 的字段就没错。

跑法（在项目根）：

    <ComfyUI>/python/python.exe tests/test_params.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _bootstrap import load_plugin  # noqa: E402

load_plugin()

from m8nai.core.errors import NaiError  # noqa: E402
from m8nai.core.nai_models import spec_of  # noqa: E402
from m8nai.core.nai_params import GenerateRequest, PreciseRef, StyleRef, build_body, nearest64  # noqa: E402

FAILS: list[str] = []


def check(condition: bool, message: str) -> None:
    if condition:
        print(f"  ok   {message}")
    else:
        print(f"  FAIL {message}")
        FAILS.append(message)


def params_of(model_id: str, **overrides) -> dict:
    request = GenerateRequest(
        prompt="1girl, solo",
        negative_prompt="bad hands",
        model=spec_of(model_id),
        **overrides,
    )
    body, _notes = build_body(request)
    return body["parameters"]


def expect_error(model_id: str, code: str, message: str, **overrides) -> None:
    try:
        params_of(model_id, **overrides)
    except NaiError as error:
        check(error.code == code, f"{message} → {code}（实际 {error.code}）")
    else:
        check(False, f"{message} → 应当抛 {code}，但没抛")


def main() -> int:
    print("[1] 尺寸取整")
    check(nearest64(830) == 832, "nearest64(830) = 832")
    check(nearest64(1) == 64, "nearest64(1) = 64")
    check(nearest64(1024) == 1024, "nearest64(1024) = 1024")

    print("[2] V4.5 Full：v4 双 prompt + 无 V5 字段")
    v45 = params_of("nai-diffusion-4-5-full")
    check(v45["params_version"] == 3, "params_version = 3")
    check("v4_prompt" in v45 and "v4_negative_prompt" in v45, "带 v4_prompt 与 v4_negative_prompt")
    check(v45["v4_prompt"]["use_order"] is True, "v4_prompt.use_order = true")
    check(v45["v4_prompt"]["caption"]["base_caption"].startswith("1girl, solo"), "base_caption 是正向提示词")
    check(
        "very aesthetic, masterpiece, no text" in v45["v4_prompt"]["caption"]["base_caption"],
        "base_caption 里已拼上 V4.5 Full 的质量词",
    )
    check(v45["v4_prompt"]["caption"]["char_captions"] == [], "char_captions 为空数组")
    check(v45["prefer_brownian"] is True, "prefer_brownian = true")
    check(v45["deliberate_euler_ancestral_bug"] is False, "deliberate_euler_ancestral_bug = false")
    check("ucPresetId" not in v45, "没有 ucPresetId（那是 V5 的）")
    check("sm" not in v45, "没有 sm")
    check(v45["negative_prompt"].startswith("lowres"), "负向以 UC 预设开头")

    print("[3] native 调度在 V4X 上被改写成 karras")
    v45_native = params_of("nai-diffusion-4-5-full", noise_schedule="native")
    check(v45_native["noise_schedule"] == "karras", "native → karras")

    print("[4] V5 Full：版本 4 + 新字段，旧字段删干净")
    v5 = params_of("nai-diffusion-5-full")
    check(v5["params_version"] == 4, "params_version = 4")
    for field, expected in (
        ("ucPresetId", "heavy"),
        ("qualityPresetId", "standard"),
        ("tag_hint_qt", 1),
        ("tag_hint_uc_preset", 2),
        ("normalize_reference_strength_multiple", True),
        ("straight_alpha", True),
        ("image_format", "png"),
    ):
        check(v5.get(field) == expected, f"{field} = {expected!r}")
    for field in ("sm", "sm_dyn", "qualityToggle", "skip_cfg_above_sigma"):
        check(field not in v5, f"V5 里没有 {field}")
    check("v4_prompt" in v5, "V5 仍然要 v4_prompt")

    print("[5] V5 Medium 档再删 cfg_rescale")
    medium = params_of("nai-diffusion-5-full-medium")
    check("cfg_rescale" not in medium, "medium 档没有 cfg_rescale")
    check("cfg_rescale" in v5, "非 medium 的 V5 有 cfg_rescale")

    print("[6] V3：有 sm，没有 v4_prompt")
    v3 = params_of("nai-diffusion-3")
    check("sm" in v3, "V3 有 sm")
    check("v4_prompt" not in v3, "V3 没有 v4_prompt")
    check(v3["params_version"] == 3, "V3 的 params_version = 3")

    print("[7] 风格参考（Vibe）")
    style = StyleRef(payload="QUJD", strength=0.6, information_extracted=1.0, pre_encoded=False)
    with_style = params_of("nai-diffusion-3", style_refs=[style])
    check(with_style["reference_image_multiple"] == ["QUJD"], "reference_image_multiple 收到载荷")
    check(with_style["reference_strength_multiple"] == [0.6], "reference_strength_multiple = [0.6]")
    check(
        with_style["reference_information_extracted_multiple"] == [1.0],
        "V3 会发 information_extracted",
    )
    v45_style = params_of("nai-diffusion-4-5-full", style_refs=[style])
    check(
        "reference_information_extracted_multiple" not in v45_style,
        "V4 系不发 information_extracted（编码时已含）",
    )

    print("[8] 参考图与模型的互斥关系")
    expect_error("nai-diffusion-5-full", "M8-NAI-015", "V5 + 风格参考被拦", style_refs=[style])
    precise = PreciseRef(payload="QUJD", mode="character&style", strength=1.0, fidelity=1.0)
    expect_error("nai-diffusion-5-full", "M8-NAI-015", "V5 + 精准参考被拦", precise_refs=[precise])
    expect_error("nai-diffusion-4-full", "M8-NAI-009", "V4 Full 不支持精准参考", precise_refs=[precise])
    expect_error(
        "nai-diffusion-4-5-full",
        "M8-NAI-009",
        "精准参考与风格参考不能同时用",
        precise_refs=[precise],
        style_refs=[style],
    )
    expect_error(
        "nai-diffusion-4-5-full-inpainting",
        "M8-NAI-009",
        "局部重绘不支持精准参考",
        precise_refs=[precise],
    )

    print("[9] 精准参考的五个字段")
    ok_precise = params_of("nai-diffusion-4-5-full", precise_refs=[precise])
    for field in (
        "director_reference_descriptions",
        "director_reference_images",
        "director_reference_information_extracted",
        "director_reference_strength_values",
        "director_reference_secondary_strength_values",
    ):
        check(field in ok_precise, f"{field} 已写入")
    description = ok_precise["director_reference_descriptions"][0]
    check(
        description["caption"]["base_caption"] == "character&style",
        "描述里的 base_caption 就是模式串",
    )
    check(description["legacy_uc"] is False, "描述里 legacy_uc = false")

    print("[10] 上层结构")
    request = GenerateRequest(prompt="x", model=spec_of("nai-diffusion-4-5-full"))
    body, _ = build_body(request)
    check(body["action"] == "generate", "action = generate")
    check(body["input"] == "x" or body["input"].startswith("x"), "input 是提示词")
    check("parameters" in body, "有 parameters")

    print()
    if FAILS:
        print(f"失败 {len(FAILS)} 项")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
