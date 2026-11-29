"""画师串组合的纯逻辑。

负责：解析「数量 / 权重」的区间写法、把用户输入洗成裸画师名、按种子抽样、拼权重语法。
不负责：读池文件以外的任何 IO（池在第一次用到时才读一次）、预设的读写、网络请求 —— 那些在节点层与路由层。

区间写法：精确值 ``3``，或闭区间 ``(3,10)``。全角括号、中文逗号、波浪号都认；
两端写反了自动换过来（写反是笔误，不是意图）。抽样永不重复 —— 同一张图里点两次同一个画师没有意义。
"""

from __future__ import annotations

import json
import random
import re
from pathlib import Path

from .errors import NaiError
from .paths import ROOT

ARTIST_PREFIX = "artist:"
POOL_FILE = ROOT / "assets" / "artist_pools.json"

MAX_PICK = 64  # 再多也塞不进提示词，纯属浪费上下文预算
MIN_WEIGHT = 0.1
MAX_WEIGHT = 10.0

# 池的 key -> 下拉里显示的名字。顺序就是下拉顺序。
MODE_LABELS: dict[str, str] = {
    "nai5": "NovelAI v5",
    "nai45": "NovelAI v4.5",
}

WEIGHT_MODES: tuple[str, ...] = ("随机权重", "无权重")

# `1.2::artist:xxx::` / `-0.5::artist:xxx::` —— 只取中间的裸名
_WEIGHTED = re.compile(r"^[-+]?[0-9]+(?:\.[0-9]+)?\s*::\s*(.*?)\s*::$")
_SPAN_EDGE = str.maketrans({"（": "(", "）": ")", "，": ",", "、": ",", "～": "~", "［": "[", "］": "]"})

_POOL_CACHE: dict[str, list[str]] = {}


def mode_key(label: str) -> str:
    """把下拉里显示的名字翻回池的 key。认不出来就当 v5。"""
    text = str(label or "").strip()
    for key, shown in MODE_LABELS.items():
        if text == shown or text == key:
            return key
    return "nai5"


def load_pool(key: str) -> list[str]:
    """读插件自带的单画师池。第一次读就缓存住，之后不再碰磁盘。"""
    cached = _POOL_CACHE.get(key)
    if cached:
        return cached

    try:
        raw = json.loads(POOL_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise NaiError(
            "M8-NAI-016",
            message="画师池文件不在",
            hint="在插件目录跑一次 tools/build_artist_pools.py <画师词典目录>，它会生成 assets/artist_pools.json",
            detail=str(POOL_FILE),
        ) from exc
    except (OSError, ValueError) as exc:
        raise NaiError(
            "M8-NAI-016",
            message="画师池文件读不出来",
            hint="删掉 assets/artist_pools.json 后重新跑 tools/build_artist_pools.py",
            detail=f"{type(exc).__name__}: {exc}",
        ) from exc

    entry = (raw.get("pools") or {}).get(key) or {}
    names = [str(n) for n in (entry.get("names") or []) if str(n).strip()]
    if not names:
        raise NaiError(
            "M8-NAI-016",
            message=f"画师池里没有 {key} 这一份",
            hint="重跑 tools/build_artist_pools.py；文件里 pools 的 key 必须是 nai5 与 nai45",
            detail=f"现有 key：{sorted((raw.get('pools') or {}).keys())}",
        )

    _POOL_CACHE[key] = names
    return names


def pool_version(key: str) -> str:
    """池对应的词典版本号，写进 info 便于对照。读不到就返回空串。"""
    try:
        raw = json.loads(POOL_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    entry = (raw.get("pools") or {}).get(key) or {}
    return str(entry.get("version") or "")


def clean_name(raw: str) -> str:
    """把一行用户输入洗成裸画师名。

    容忍 ``artist:xxx``、``1.2::artist:xxx::``、``(artist:xxx)``、行尾逗号这几种写法。
    名字里的括号与空格是画师名的一部分（``moo_(umineko)``），只剥最外层那对包裹用的。
    """
    text = str(raw or "").strip().strip("\t\r\n,").strip()
    if not text:
        return ""

    matched = _WEIGHTED.match(text)
    if matched:
        text = matched.group(1)

    # 只剥成对包住整个名字的括号，不动名字内部的
    for left, right in (("(", ")"), ("[", "]"), ("{", "}")):
        if len(text) > 1 and text.startswith(left) and text.endswith(right):
            text = text[1:-1].strip()

    if text.lower().startswith(ARTIST_PREFIX):
        text = text[len(ARTIST_PREFIX):]

    return text.replace("::", ":").strip()


def parse_names(text: str) -> list[str]:
    """一行一个画师，去空行、去重（不分大小写）、保持原顺序。"""
    names: list[str] = []
    seen: set[str] = set()
    for line in str(text or "").splitlines():
        name = clean_name(line)
        if not name:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        names.append(name)
    return names


def parse_prompt_names(prompt: str) -> list[str]:
    """从一段已经拼好的画师串里反解出名字，用于展示与重新赋权。"""
    return [name for name in (clean_name(part) for part in str(prompt or "").split(",")) if name]


def parse_span(
    spec: object,
    *,
    field: str,
    minimum: float,
    maximum: float,
    integer: bool = True,
) -> tuple[float, float]:
    """解析 ``3`` 或 ``(3,10)``，返回闭区间两端（已按边界夹紧）。"""
    text = str(spec if spec is not None else "").strip().translate(_SPAN_EDGE)
    if not text:
        raise NaiError(
            "M8-NAI-017",
            message=f"{field}没填",
            hint="填一个数（如 3）或一个闭区间（如 (3,10)）",
            detail=repr(spec),
        )

    if len(text) > 1 and text[0] in "([" and text[-1] in ")]":
        text = text[1:-1]

    parts = [piece.strip() for piece in re.split(r"[,~]", text) if piece.strip()]
    try:
        numbers = [float(piece) for piece in parts]
    except ValueError as exc:
        raise NaiError(
            "M8-NAI-017",
            message=f"{field}写法看不懂",
            hint="只认两种：一个数（3），或一个闭区间（(3,10)）",
            detail=repr(spec),
        ) from exc

    if len(numbers) == 1:
        low = high = numbers[0]
    elif len(numbers) == 2:
        low, high = sorted(numbers)
    else:
        raise NaiError(
            "M8-NAI-017",
            message=f"{field}里有 {len(numbers)} 个数",
            hint="区间只要两端，写成 (最小,最大) 或 (最大,最小) 都行",
            detail=repr(spec),
        )

    if integer:
        low, high = float(round(low)), float(round(high))

    low = min(max(low, minimum), maximum)
    high = min(max(high, minimum), maximum)
    if integer:
        return int(low), int(high)
    return low, high


def pick_names(pool: list[str], low: int, high: int, rng: random.Random) -> list[str]:
    """从池里随机抽，不重复。池子比要的少就整池给出去。"""
    wanted = rng.randint(low, high)
    if wanted >= len(pool):
        return list(pool)
    return rng.sample(pool, wanted)


def format_weight(value: float) -> str:
    """NAI 的权重写法只要有效数字：1.00 写 1，2.35 写 2.35。"""
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return text or "0"


def build_prompt(names: list[str], weight_span: tuple[float, float] | None, rng: random.Random) -> str:
    """把名字拼成提示词片段。``weight_span`` 为 None 时不带权重。"""
    pieces: list[str] = []
    for name in names:
        if weight_span is None:
            pieces.append(f"{ARTIST_PREFIX}{name}")
        else:
            weight = rng.uniform(weight_span[0], weight_span[1])
            pieces.append(f"{format_weight(weight)}::{ARTIST_PREFIX}{name}::")
    return ", ".join(pieces)


def roll(
    *,
    pool: list[str],
    count_spec: object,
    weight_mode: str,
    weight_spec: object,
    seed: int,
    weight_seed: int | None = None,
) -> tuple[str, list[str]]:
    """抽一批并拼好。返回 (提示词, 名字表)。

    名字只由 seed 决定，权重只由 weight_seed 决定 —— 两路随机分开，
    「同一个 seed、换个 weight_seed」就是换一版权重、名字不动。
    不给 weight_seed 时退回 seed，保持旧行为。
    """
    low, high = parse_span(count_spec, field="抽取数量", minimum=1, maximum=MAX_PICK)

    weight_span: tuple[float, float] | None = None
    if str(weight_mode or "").strip() == "随机权重":
        weight_span = parse_span(
            weight_spec, field="权重范围", minimum=MIN_WEIGHT, maximum=MAX_WEIGHT, integer=False
        )

    rng = random.Random(int(seed))
    names = pick_names(pool, low, high, rng)
    weight_rng = rng if weight_seed is None else random.Random(int(weight_seed))
    return build_prompt(names, weight_span, weight_rng), names


def reweight(prompt: str, *, weight_spec: object, seed: int) -> str:
    """给一段已有的画师串重新随机赋权。名字不动，只换每条的权重。"""
    names = parse_prompt_names(prompt)
    if not names:
        raise NaiError(
            "M8-NAI-018",
            message="没有可赋权的画师",
            hint="先抽一批，或者在小词典里填几行画师名",
        )
    weight_span = parse_span(weight_spec, field="权重范围", minimum=MIN_WEIGHT, maximum=MAX_WEIGHT, integer=False)
    return build_prompt(names, weight_span, random.Random(int(seed)))


def preset_dir() -> Path:
    """用户预设目录。运行时才建，导入阶段不碰磁盘。"""
    from .paths import DATA_DIR

    path = DATA_DIR / "artist_presets"
    path.mkdir(parents=True, exist_ok=True)
    return path


def list_presets() -> list[str]:
    """预设目录里的 .txt 名字（不带后缀），按名字排序。"""
    try:
        files = sorted(p.stem for p in preset_dir().glob("*.txt") if p.is_file())
    except OSError:
        return []
    return files


# Windows 文件名里不能出现的字符。中文、空格、括号都留着，用户想起什么名就起什么名。
_BAD_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


def _preset_path(name: str) -> Path:
    """把预设名映射成目录下的 .txt。名字里的非法字符换成下划线，防止跳出目录。"""
    text = str(name or "").strip()
    if not text:
        raise NaiError(
            "M8-NAI-019",
            message="预设名是空的",
            hint="先给预设起个名字，比如 my_artists 或 常用画师",
        )
    cleaned = _BAD_NAME.sub("_", text).strip(" .")
    if not cleaned:
        raise NaiError(
            "M8-NAI-019",
            message=f"预设名「{text}」当不了文件名",
            hint="避开 \\ / : * ? \" < > | 这几个字符，其余随便",
            detail=repr(name),
        )
    return preset_dir() / f"{cleaned}.txt"


def read_preset(name: str) -> str:
    """读一份预设的原始文本。"""
    path = _preset_path(name)
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise NaiError(
            "M8-NAI-019",
            message=f"预设「{name}」不存在",
            hint=f"看一眼 {preset_dir()} 里有没有这个 txt；换过电脑或删过 data/ 都会让它消失",
            detail=str(path),
        ) from exc
    except OSError as exc:
        raise NaiError(
            "M8-NAI-019",
            message=f"预设「{name}」读不出来",
            hint="检查文件权限，或者换一份预设",
            detail=f"{type(exc).__name__}: {exc}",
        ) from exc


def save_preset(name: str, text: str) -> str:
    """把小词典存成预设。存之前先洗一遍，落盘的一定是一行一个干净名字。"""
    names = parse_names(text)
    if not names:
        raise NaiError(
            "M8-NAI-018",
            message="小词典是空的，没东西可存",
            hint="先在小词典框里一行一个画师填进去",
        )
    path = _preset_path(name)
    try:
        path.write_text("\n".join(names) + "\n", encoding="utf-8")
    except OSError as exc:
        raise NaiError(
            "M8-NAI-019",
            message=f"预设「{name}」写不进去",
            hint=f"检查 {preset_dir()} 的写入权限",
            detail=f"{type(exc).__name__}: {exc}",
        ) from exc
    return path.stem


def delete_preset(name: str) -> str:
    """删一份预设。文件本来就不在也算成功，免得前端要区分两种失败。"""
    path = _preset_path(name)
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        raise NaiError(
            "M8-NAI-019",
            message=f"预设「{name}」删不掉",
            hint="文件可能被别的程序占着，关掉再试",
            detail=f"{type(exc).__name__}: {exc}",
        ) from exc
    return path.stem
