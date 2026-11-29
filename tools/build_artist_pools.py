"""从画师词典镜像里抽出「纯单画师名」，生成插件自带的画师池。

只做一件事：读词典的 entries[*].tags，丢掉一切画师串 / 权重语法 / 整段提示词，
留下单个画师名，去重排序后写进 assets/artist_pools.json。

词典目录由命令行传入，不写死，方便别人用自己的镜像重建。
用法：
    python tools/build_artist_pools.py <词典项目目录>
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

# entries[*].tags 形如 "artist:amejaga"，但也可能是画师串或整段提示词
ARTIST_PREFIX = re.compile(r"^artist:(.+)$", re.IGNORECASE)
# 裸名：不含逗号/括号/冒号语法，用来收那批漏了 artist: 前缀的条目
BARE_NAME = re.compile(r"^[^,{}\[\]:]+$")
# 质量词与常规提示词术语，出现在裸名位说明这条不是画师
STOPWORDS = {
    "masterpiece", "best quality", "amazing quality", "very aesthetic",
    "absurdres", "highres", "newest", "no text", "nsfw", "game cg",
    "official art", "artist collaboration", "flat color", "vivid colors",
    "ultra-detailed", "8k resolution", "movie perspective", "dynamic angle",
    "cinematic angle", "foreshortening", "coloring", "steam",
}


def _is_junk(name: str) -> bool:
    low = name.strip().lower()
    if not low or low in STOPWORDS:
        return True
    # 只有一个词、又全是 ASCII 字母且极短，多半是残片（如 ".sin"）
    return bool(re.fullmatch(r"[.\s]+", low))


def extract_names(entries: list[dict]) -> list[str]:
    """从一本词典的 entries 里取全部纯单画师名。"""
    names: set[str] = set()
    for entry in entries:
        tags = (entry.get("tags") or "").strip()
        if not tags:
            continue
        # 画师串：多画师、权重语法、括号包裹，一律不要
        if tags.count("artist:") > 1 or "::" in tags:
            continue
        if any(ch in tags for ch in "{[]}"):
            continue

        hit = ARTIST_PREFIX.match(tags)
        if hit:
            name = hit.group(1).strip()
            # 带逗号说明后面还跟着别的词，不是纯单画师
            if "," in tags:
                continue
        elif BARE_NAME.match(tags):
            name = tags
        else:
            continue

        name = name.strip().rstrip(",").strip()
        if not name or _is_junk(name):
            continue
        names.add(name)
    return sorted(names, key=str.lower)


def main() -> int:
    if len(sys.argv) < 2:
        print("用法: python tools/build_artist_pools.py <词典项目目录>", file=sys.stderr)
        return 2

    src = Path(sys.argv[1]).resolve()
    out_path = Path(__file__).resolve().parent.parent / "assets" / "artist_pools.json"

    pools: dict[str, dict] = {}
    for key, label in (
        ("artist_nai5_personal", "nai5"),
        ("artist_nai45_personal", "nai45"),
    ):
        raw = json.loads((src / "data" / f"{key}.json").read_text(encoding="utf-8"))
        entries = raw.get("entries") or []
        names = extract_names(entries)
        pools[label] = {
            "label": {
                "nai5": "NovelAI v5",
                "nai45": "NovelAI v4.5",
            }[label],
            "source": key,
            "version": raw.get("version") or "",
            "names": names,
        }
        print(f"{label}: {len(entries)} 条 -> {len(names)} 个单画师")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"generatedBy": "tools/build_artist_pools.py", "pools": pools}
    out_path.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    size_kb = out_path.stat().st_size / 1024
    print(f"写入 {out_path} （{size_kb:.0f} KB）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
