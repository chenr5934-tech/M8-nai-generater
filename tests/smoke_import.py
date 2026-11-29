"""冒烟：三个节点都在、契约齐、错误码表完整。

跑法（在项目根）：

    <ComfyUI>/python/python.exe tests/smoke_import.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _bootstrap import load_plugin  # noqa: E402

FAILS: list[str] = []


def check(condition: bool, message: str) -> None:
    if condition:
        print(f"  ok   {message}")
    else:
        print(f"  FAIL {message}")
        FAILS.append(message)


def main() -> int:
    print("[1] 加载插件包")
    plugin = load_plugin()
    print(f"  版本 {plugin.__version__}")

    print("[2] 节点表")
    classes = plugin.NODE_CLASS_MAPPINGS
    names = plugin.NODE_DISPLAY_NAME_MAPPINGS
    check(len(classes) == 4, f"节点数量 = 4（实际 {len(classes)}）")
    for key in (
        "M8_NAIapiGenerater",
        "M8_NAIStyleReference",
        "M8_NAIPreciseReference",
        "M8_NAIArtistMixer",
    ):
        check(key in classes, f"{key} 在 NODE_CLASS_MAPPINGS 里")
        check(key in names, f"{key} 有显示名")
    check(
        names.get("M8_NAIapiGenerater") == "M8 NAIapi generater",
        "主节点显示名逐字是「M8 NAIapi generater」",
    )

    print("[3] 主节点契约")
    main_node = classes["M8_NAIapiGenerater"]
    spec = main_node.INPUT_TYPES()
    required = spec.get("required", {})
    optional = spec.get("optional", {})
    for field in (
        "token",
        "model",
        "prompt",
        "negative_prompt",
        "size_preset",
        "width",
        "height",
        "sampler",
        "noise_schedule",
        "steps",
        "cfg_scale",
        "seed",
        "n_samples",
        "quality_toggle",
        "uc_preset",
    ):
        check(field in required, f"必填参数 {field}")
    for field in ("style_ref", "precise_ref", "base_url", "timeout"):
        check(field in optional, f"可选输入 {field}")
    check(main_node.RETURN_TYPES == ("IMAGE", "STRING"), "返回 (IMAGE, STRING)")
    check(main_node.FUNCTION == "execute", "FUNCTION = execute")
    check(not main_node.OUTPUT_NODE, "OUTPUT_NODE 为 False")
    check(main_node.CATEGORY == "M8/NAI 云生图", f"CATEGORY = M8/NAI 云生图（实际 {getattr(main_node, 'CATEGORY', None)!r}）")

    print("[4] 两个参考节点契约")
    style_node = classes["M8_NAIStyleReference"]
    check(style_node.RETURN_TYPES == ("M8_NAI_STYLE",), "风格参考返回 M8_NAI_STYLE")
    check("image" in style_node.INPUT_TYPES()["required"], "风格参考要 image")

    precise_node = classes["M8_NAIPreciseReference"]
    check(precise_node.RETURN_TYPES == ("M8_NAI_PRECISE",), "精准参考返回 M8_NAI_PRECISE")
    precise_required = precise_node.INPUT_TYPES()["required"]
    for field in ("image", "mode", "strength", "fidelity"):
        check(field in precise_required, f"精准参考参数 {field}")

    print("[4b] 画师串组合节点契约")
    mixer_node = classes["M8_NAIArtistMixer"]
    check(mixer_node.RETURN_TYPES == ("STRING", "STRING"), "画师节点返回 (STRING, STRING)")
    check(mixer_node.RETURN_NAMES == ("prompt", "info"), "画师节点输出名 (prompt, info)")
    check(mixer_node.FUNCTION == "execute", "画师节点 FUNCTION = execute")
    check(mixer_node.CATEGORY == "M8/NAI 云生图", "画师节点同分类")
    mixer_required = mixer_node.INPUT_TYPES()["required"]
    for field in (
        "mode",
        "count",
        "weight_mode",
        "weight_range",
        "seed",
        "weight_seed",
        "use_custom",
        "custom_names",
        "preset",
    ):
        check(field in mixer_required, f"画师节点参数 {field}")

    print("[5] 错误码表")
    from m8nai.core import errors  # noqa: PLC0415

    for number in range(1, 20):
        code = f"M8-NAI-{number:03d}"
        check(code in errors.ERRORS, f"{code} 有登记")
    for code, pair in errors.ERRORS.items():
        check(isinstance(pair, tuple) and len(pair) == 2, f"{code} 是 (消息, 建议) 二元组")

    print("[6] 模型表")
    from m8nai.core import nai_models  # noqa: PLC0415

    check(len(nai_models._MODELS) == 17, f"模型 17 个（实际 {len(nai_models._MODELS)}）")
    check(len(nai_models.MODEL_CHOICES) == 9, f"下拉里 9 个可生图的（实际 {len(nai_models.MODEL_CHOICES)}）")
    check(
        not any(nai_models.spec_of(choice).is_inpaint for choice in nai_models.MODEL_CHOICES),
        "下拉里不能出现局部重绘版本",
    )
    check(
        len(nai_models.INPAINT_CHOICES) == 8,
        f"局部重绘 8 个（实际 {len(nai_models.INPAINT_CHOICES)}），留在 _MODELS 里给旧工作流认 ID",
    )
    check(len(nai_models.SAMPLERS) == 5, "采样器 5 个")
    check(len(nai_models.NOISE_SCHEDULES) == 4, "噪声调度 4 个")
    check(len(nai_models.SIZE_PRESETS) == 12, "尺寸预设 12 项（含自定义）")
    for model in nai_models._MODELS:
        check(bool(model.id), f"{model.label} 有 id")
        check(model.id in str(model.display), f"{model.id} 出现在 display 里")

    print()
    if FAILS:
        print(f"失败 {len(FAILS)} 项")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
