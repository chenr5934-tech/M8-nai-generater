"""画师串组合节点。

负责什么：从一个画师池里随机抽若干名字，拼成 `artist:xxx, artist:yyy` 这样一段
可以直接塞进主节点提示词开头的串；可选给每个名字套随机权重。

不负责什么：不联系 NovelAI、不生成图片、不认识模型。它只产出文本。

池子有三个来源，优先级 预设 > 小词典 > 内置：
- 内置池由 tools/build_artist_pools.py 从画师词典镜像生成，落 assets/artist_pools.json
- 小词典就是节点上这个多行框，一行一个画师
- 预设是存在 data/artist_presets 下的 txt，靠前端按钮导出/载入
"""

from __future__ import annotations

from ...core import artist_mixer
from ...core.artist_mixer import (
    MAX_PICK,
    MAX_WEIGHT,
    MIN_WEIGHT,
    MODE_LABELS,
    WEIGHT_MODES,
    format_weight,
    list_presets,
    load_pool,
    mode_key,
    parse_names,
    parse_prompt_names,
    parse_span,
    pool_version,
    read_preset,
    roll,
)
from ...core.errors import NaiError

NO_PRESET = "（不用预设）"


def _preset_choices() -> list[str]:
    """下拉选项。目录读不出来时只给「不用预设」，别让整个节点定义炸掉。"""
    try:
        return [NO_PRESET, *list_presets()]
    except Exception:
        return [NO_PRESET]


class M8NAIArtistMixer:
    """M8 · NAI 画师串组合"""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "mode": (
                    list(MODE_LABELS.values()),
                    {
                        "default": MODE_LABELS["nai5"],
                        "tooltip": "用哪本词典的单画师池。切到 v4.5 会换成 v4.5 那本"
                        "（3411 个名字），两本的画风取向不一样，混用会打架。",
                    },
                ),
                "count": (
                    "STRING",
                    {
                        "default": "(3,6)",
                        "multiline": False,
                        "tooltip": "抽几个画师。填单个数字就是精确值，填 (3,10) 就是闭区间里随机，"
                        "全角括号和逗号也认。上限 64。",
                    },
                ),
                "weight_mode": (
                    list(WEIGHT_MODES),
                    {
                        "default": "无权重",
                        "tooltip": "无权重就拼 `artist:xxx`；随机权重会给每个名字套一个区间内随机的权重，"
                        "写成 `2.35::artist:xxx::`。",
                    },
                ),
                "weight_range": (
                    "STRING",
                    {
                        "default": "(1,5)",
                        "multiline": False,
                        "tooltip": "权重区间，闭区间。只在「随机权重」下生效。范围 0.1–10，"
                        "超过 5 的画师容易把画面压死，慎用。",
                    },
                ),
                "seed": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 0xFFFFFFFFFFFFFFFF,
                        "control_after_generate": True,
                        "tooltip": "决定抽到哪些名字。同一颗种子抽出来的是同一批人，"
                        "所以想留住一批满意的就锁死它。",
                    },
                ),
                "weight_seed": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 0xFFFFFFFFFFFFFFFF,
                        "control_after_generate": True,
                        "tooltip": "只决定权重，不影响抽到谁。配合「赋权重」按钮用：名字不动，"
                        "只换一版权重。",
                    },
                ),
                "use_custom": (
                    "BOOLEAN",
                    {
                        "default": False,
                        "tooltip": "打开就只在下面的小词典里抽，不碰内置池。适合自己攒一批固定画师。",
                    },
                ),
                "custom_names": (
                    "STRING",
                    {
                        "default": "",
                        "multiline": True,
                        "dynamicPrompts": False,
                        "tooltip": "小词典：一行一个画师，裸名或 `artist:xxx` 都行，会自动洗掉权重与括号。"
                        "打开上面的开关才生效。",
                    },
                ),
                "preset": (
                    _preset_choices(),
                    {
                        "default": NO_PRESET,
                        "tooltip": "从 data/artist_presets 里载入一份存好的小词典。"
                        "选了预设就优先用预设，忽略小词典框和内置池。",
                    },
                ),
                "pinned_prompt": (
                    "STRING",
                    {
                        "default": "",
                        "multiline": True,
                        "dynamicPrompts": False,
                        "tooltip": (
                            "定稿。非空时直接用这一串出图，不再抽卡 —— 节点上的「用这一版」就是往里写。\n"
                            "想重新抽就点「清除定稿」把它清空。\n"
                            "小词典是抽卡的来源，定稿是抽卡的结果，两者互不影响。"
                        ),
                    },
                ),
                "auto_seed": (
                    "BOOLEAN",
                    {
                        "default": True,
                        "label_on": "每次点都换种子",
                        "label_off": "固定用节点上的种子",
                        "tooltip": (
                            "开着：点「抽一版」「赋权重」都摇新种子，连点连变。\n"
                            "关掉：用节点上填的 seed / weight_seed，同样的种子出同样的结果，便于复现。\n"
                            "只影响按钮，不影响出图 —— 出图永远用 widget 上当前那个种子。"
                        ),
                    },
                ),
            },
        }

    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("prompt", "info")
    FUNCTION = "execute"
    CATEGORY = "M8/NAI 云生图"
    DESCRIPTION = "从画师池里随机抽若干画师，拼成可接进主节点提示词的画师串。"
    OUTPUT_NODE = False

    def execute(
        self,
        mode: str,
        count: str,
        weight_mode: str,
        weight_range: str,
        seed: int,
        weight_seed: int,
        use_custom: bool,
        custom_names: str,
        preset: str,
        pinned_prompt: str = "",
        auto_seed: bool = True,
    ):
        # 定稿优先：非空就直接用，不再抽卡，也不碰小词典
        if pinned_prompt and pinned_prompt.strip():
            text = pinned_prompt.strip()
            names = parse_prompt_names(text)
            lines = [
                "模式：定稿（不抽卡）",
                f"画师数：{len(names)}",
                "",
                text,
            ]
            return (text, "\n".join(lines))

        key = mode_key(mode)
        notes: list[str] = []

        if preset and preset != NO_PRESET:
            text = read_preset(preset)
            pool = parse_names(text)
            if not pool:
                raise NaiError(
                    "M8-NAI-018",
                    message=f"预设「{preset}」里没有可用的画师名",
                    hint="打开这个预设的 txt 看一眼，确认是一行一个画师；空文件或全是注释都会被判为空",
                )
            source = f"预设 {preset}（{len(pool)} 名）"
        elif use_custom:
            pool = parse_names(custom_names)
            if not pool:
                raise NaiError(
                    "M8-NAI-018",
                    message="小词典是空的",
                    hint="在小词典框里一行一个画师填进去，或者把「用内置池」那个开关关掉",
                )
            source = f"小词典（{len(pool)} 名）"
        else:
            pool = load_pool(key)
            source = f"{MODE_LABELS.get(key, key)}（{len(pool)} 名）· 内置"
            version = pool_version(key)
            if version:
                notes.append(f"词典版本 {version}")

        prompt, names = roll(
            pool=pool,
            count_spec=count,
            weight_mode=weight_mode,
            weight_spec=weight_range,
            seed=seed,
            weight_seed=weight_seed,
        )

        low, high = parse_span(count, field="抽取数量", minimum=1, maximum=MAX_PICK)
        span_text = f"{int(low)}" if int(low) == int(high) else f"{int(low)}–{int(high)}"

        weight_text = "无权重"
        if weight_mode == "随机权重":
            wlow, whigh = parse_span(
                weight_range, field="权重范围", minimum=MIN_WEIGHT, maximum=MAX_WEIGHT, integer=False
            )
            weight_text = f"随机 {format_weight(wlow)}–{format_weight(whigh)}"

        lines = [
            f"画师池：{source}",
            f"抽取：{span_text}（这次 {len(names)} 名）",
            f"权重：{weight_text}",
            f"种子：{seed} · 权重种子：{weight_seed}",
            *notes,
            "",
            prompt,
        ]
        return (prompt, "\n".join(lines))


__all__ = ["M8NAIArtistMixer", "NO_PRESET"]
