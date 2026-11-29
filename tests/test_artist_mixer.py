"""画师串组合的纯逻辑自测。

只测 core/artist_mixer.py，不碰 ComfyUI、不联网。
跑法（项目根）：
    PYTHONIOENCODING=utf-8 <ComfyUI>/python/python.exe tests/test_artist_mixer.py
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _bootstrap import load_plugin  # noqa: E402

load_plugin()

from m8nai.core import artist_mixer as m  # noqa: E402
from m8nai.core.errors import NaiError  # noqa: E402

FAILS: list[str] = []


def check(ok: bool, message: str) -> None:
    if ok:
        print(f"  ok   {message}")
    else:
        print(f"  FAIL {message}")
        FAILS.append(message)


def expect_error(code: str, fn, message: str) -> None:
    try:
        fn()
    except NaiError as exc:
        check(exc.code == code, f"{message}（报 {exc.code}）")
    except Exception as exc:  # noqa: BLE001
        check(False, f"{message}（抛了 {type(exc).__name__}: {exc}）")
    else:
        check(False, f"{message}（没有报错）")


def main() -> int:
    print("[1] 画师池")
    nai5 = m.load_pool("nai5")
    nai45 = m.load_pool("nai45")
    check(len(nai5) > 10000, f"nai5 池子够大（{len(nai5)}）")
    check(len(nai45) > 2000, f"nai45 池子够大（{len(nai45)}）")
    check(len(set(nai5)) == len(nai5), "nai5 无重复")
    check(all("artist:" not in name for name in nai5[:200]), "池子里存的是裸名，不带 artist: 前缀")
    check(m.mode_key("NovelAI v5") == "nai5", "显示名能认出 nai5")
    check(m.mode_key("NovelAI v4.5") == "nai45", "显示名能认出 nai45")
    check(m.mode_key("胡说八道") == "nai5", "认不出的当 nai5")

    print("[2] 区间解析")
    check(m.parse_span("3", field="t", minimum=1, maximum=64) == (3.0, 3.0), "单数字 = 精确值")
    check(m.parse_span("(3,10)", field="t", minimum=1, maximum=64) == (3.0, 10.0), "半角区间")
    check(m.parse_span("（3，10）", field="t", minimum=1, maximum=64) == (3.0, 10.0), "全角括号逗号也认")
    check(m.parse_span("2~6", field="t", minimum=1, maximum=64) == (2.0, 6.0), "波浪号区间")
    check(m.parse_span("10,3", field="t", minimum=1, maximum=64) == (3.0, 10.0), "两端写反会自动摆正")
    check(m.parse_span("(0,999)", field="t", minimum=1, maximum=64) == (1.0, 64.0), "超界按边界夹紧")
    expect_error("M8-NAI-017", lambda: m.parse_span("", field="t", minimum=1, maximum=64), "空值报 017")
    expect_error("M8-NAI-017", lambda: m.parse_span("abc", field="t", minimum=1, maximum=64), "乱写报 017")
    expect_error("M8-NAI-017", lambda: m.parse_span("(1,2,3)", field="t", minimum=1, maximum=64), "三个数报 017")

    print("[3] 名字清洗")
    check(m.clean_name("1.4::artist:foo bar::") == "foo bar", "剥权重外壳与前缀")
    check(m.clean_name("artist:qux") == "qux", "剥 artist: 前缀")
    check(m.clean_name("(artist:baz)") == "baz", "剥成对包裹")
    check(m.clean_name("  AmEjAgA  ") == "AmEjAgA", "去首尾空白但保留大小写")

    print("[4] 小词典解析")
    names = m.parse_names("artist:aaa\nbbb\n\n1.2::artist:ccc::\nAAA")
    check(names == ["aaa", "bbb", "ccc"], "按行洗名并按小写去重")
    check(m.parse_prompt_names("1.5::artist:aaa::, artist:bbb") == ["aaa", "bbb"], "从已拼串反解名字")

    print("[5] 抽卡")
    prompt, picked = m.roll(
        pool=nai5, count_spec="(3,5)", weight_mode="无权重", weight_spec="(1,5)", seed=42
    )
    check(3 <= len(picked) <= 5, f"数量落在区间内（{len(picked)}）")
    check(len(set(picked)) == len(picked), "同一批不重复")
    check(all(part.startswith("artist:") for part in prompt.split(", ")), "无权重时每项都是 artist:xxx")
    again, picked2 = m.roll(
        pool=nai5, count_spec="(3,5)", weight_mode="无权重", weight_spec="(1,5)", seed=42
    )
    check(prompt == again and picked == picked2, "同一个 seed 结果完全可复现")

    weighted, wnames = m.roll(
        pool=nai5,
        count_spec="(3,5)",
        weight_mode="随机权重",
        weight_spec="(1,5)",
        seed=42,
        weight_seed=7,
    )
    check(wnames == picked, "换 weight_seed 不动名单")
    check(weighted != prompt, "换 weight_seed 会换一版权重")
    check(all(part.endswith("::") and "::artist:" in part for part in weighted.split(", ")), "有权重时形如 2.3::artist:xxx::")
    values = [float(part.split("::")[0]) for part in weighted.split(", ")]
    check(all(1.0 <= v <= 5.0 for v in values), "权重都落在 (1,5) 内")
    weighted2, _ = m.roll(
        pool=nai5,
        count_spec="(3,5)",
        weight_mode="随机权重",
        weight_spec="(1,5)",
        seed=42,
        weight_seed=7,
    )
    check(weighted == weighted2, "weight_seed 也可复现")

    print("[6] 重新赋权")
    rew = m.reweight(prompt, weight_spec="(1,3)", seed=5)
    check(rew.count("::") == prompt.count(",") * 2 + 2, "项数没变")
    vals = [float(part.split("::")[0]) for part in rew.split(", ")]
    check(all(1.0 <= v <= 3.0 for v in vals), "新权重落在 (1,3) 内")
    names_after = m.parse_prompt_names(rew)
    check(names_after == picked, "名字一个没丢")
    expect_error("M8-NAI-018", lambda: m.reweight("", weight_spec="(1,3)", seed=1), "空串报 018")

    print("[7] 预设文件")
    stem = "_自测_临时预设"
    saved = m.save_preset(stem, "artist:aaa\nbbb")
    check(saved == stem, "存盘返回文件名")
    check(stem in m.list_presets(), "列表里能看见")
    check(m.read_preset(stem).splitlines() == ["aaa", "bbb"], "读回来的内容经过洗名")
    m.delete_preset(stem)
    check(stem not in m.list_presets(), "删掉后列表里没有")
    expect_error("M8-NAI-018", lambda: m.save_preset(stem, "   \n\n"), "空内容报 018")
    expect_error("M8-NAI-019", lambda: m.read_preset("绝对不存在的预设"), "读不存在的预设报 019")

    print("[8] 边界")
    big = m.roll(pool=["only-one"], count_spec="(5,8)", weight_mode="无权重", weight_spec="(1,5)", seed=1)
    check(len(big[1]) == 1, "池子不够就给全部，不报错")
    span = m.parse_span("64", field="t", minimum=1, maximum=m.MAX_PICK)
    check(span == (64.0, 64.0), "上限 64 允许")
    rng = random.Random(0)
    check(m.format_weight(1.0) == "1" and m.format_weight(2.50) == "2.5", "权重写法去掉多余的零")

    print()
    if FAILS:
        print(f"失败 {len(FAILS)} 项")
        for item in FAILS:
            print(f"  - {item}")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
