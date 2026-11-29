"""错误码与异常。

规矩两条：

1. 每条对外失败路径都有一个码，码和 docs/ERROR-PLAYBOOK.md 逐行对得上。
2. 底层异常（URLError / HTTPError / JSONDecodeError / OSError）必须在这里被包成
   NaiError 再往上抛，原始文本塞进 detail —— 不要把 urllib 的原始异常直接丢给
   ComfyUI，那玩意儿在节点上只会显示一坨 traceback。
"""

from __future__ import annotations

from typing import Any

SHELF = "NAI"

# code -> (短标题, 修复建议)
ERRORS: dict[str, tuple[str, str]] = {
    "M8-NAI-001": (
        "还没有配置 NovelAI 的 API 密钥",
        "到 https://novelai.net/settings/account 生成 Persistent API Token（pst- 开头），"
        "贴进本节点的 token 栏，或点节点上的「保存密钥」存到服务端",
    ),
    "M8-NAI-002": (
        "存着的密钥不是给这个地址用的",
        "接口地址被改过。把 token 重新保存一次，或把它清空改用服务端已存的那份",
    ),
    "M8-NAI-003": (
        "连不上 NovelAI",
        "检查网络与代理设置；只支持直连或系统级代理，节点本身不读 HTTP_PROXY 之外的自定义配置",
    ),
    "M8-NAI-004": (
        "接口返回了非 200",
        "看 detail 里的状态码与响应正文：401=密钥无效或过期，402=Anlas 不足，"
        "429=请求太快被限流，500=服务端问题换个模型再试",
    ),
    "M8-NAI-005": (
        "响应不是一个合法的 ZIP",
        "多半是请求体里少了 v4_prompt / v4_negative_prompt，或者模型 ID 写错。"
        "把 detail 里的前 200 字节贴出来看",
    ),
    "M8-NAI-006": (
        "服务端返回里没有成品图",
        "ZIP 为空包，或流里只有中间帧。降低尺寸或步数再试；连续出现请检查账号状态",
    ),
    "M8-NAI-007": (
        "流式响应解析失败",
        "V5 的返回是一帧帧 MessagePack。把 detail 里的头部字节贴出来，"
        "如果是 multipart 而不是裸帧，说明接口换了封装",
    ),
    "M8-NAI-008": (
        "参数越界",
        "宽高须为 64 的倍数且不超过 1536x2048；步数 1-50；CFG 0-10；n_samples 1-4",
    ),
    "M8-NAI-009": (
        "当前模型不支持这个功能",
        "见 detail。风格参考支持 V3 / V4 / V4.5，精准参考只支持 V4.5 的 curated 与 full；"
        "这两套参考互斥，接上其中一个，另一个的输入口会自动消失",
    ),
    "M8-NAI-010": (
        "参考图是空的",
        "参考节点没接到图上，或者接进来的是空批次",
    ),
    "M8-NAI-011": (
        "参考图数量超限",
        "风格参考最多 16 张，精准参考最多 4 张",
    ),
    "M8-NAI-012": (
        "图片编解码失败",
        "参考图可能是 16 位深、CMYK 或损坏的 PNG。先在本机用画图另存成 8 位 PNG 再试",
    ),
    "M8-NAI-013": (
        "密钥写不进磁盘",
        "检查插件目录下 data/ 的写入权限；被占用或只读盘会让这一步失败",
    ),
    "M8-NAI-014": (
        "NovelAI 拒绝了这次请求",
        "detail 里是服务端原话。常见于提示词触发了内容策略，或模型 ID 与账号档位不匹配",
    ),
    "M8-NAI-015": (
        "V5 模型不支持参考图",
        "V5 取消了 Vibe / Precise Reference 接口。要用参考图请换 V4.5 或更早的模型",
    ),
    "M8-NAI-016": (
        "画师池读不出来",
        "插件 assets/artist_pools.json 缺失或损坏。用 tools/build_artist_pools.py 对着画师词典镜像重新生成一次",
    ),
    "M8-NAI-017": (
        "区间写法看不懂",
        "数量与权重都支持两种写法：单个数字（如 5），或括号区间（如 (3,10)）。全角括号和逗号也认，但中间不要加别的字",
    ),
    "M8-NAI-018": (
        "没有可用的画师名",
        "小词典是空的，或待赋权重的串里一个画师都没解析出来。检查换行分隔的名单有没有内容",
    ),
    "M8-NAI-019": (
        "预设读写失败",
        "检查插件目录下 data/artist_presets 的读写权限；目录名只能是普通文件名，不要带路径分隔符",
    ),
}


def describe(code: str) -> tuple[str, str]:
    """取码对应的文案。认不出的码返回原码本身，不要抛 —— 报错时再抛错就没法看了。"""
    return ERRORS.get(code, (code, ""))


class NaiError(Exception):
    """带码的对外异常。detail 只放排错线索，绝不放密钥。"""

    def __init__(
        self,
        code: str,
        message: str = "",
        hint: str = "",
        detail: Any = "",
    ) -> None:
        self.code = code
        default_message, default_hint = describe(code)
        self.message = message or default_message
        self.hint = hint or default_hint
        self.detail = detail
        super().__init__(self.message)

    def format_for_node(self) -> str:
        """节点执行函数里往上抛之前转成人话，ComfyUI 会原样显示在红色气泡里。"""
        parts = [f"[{self.code}] {self.message}"]
        if self.hint:
            parts.append(f"怎么办：{self.hint}")
        if self.detail:
            parts.append(f"细节：{self.detail}")
        return "\n".join(parts)

    def __str__(self) -> str:
        return self.format_for_node()


def wrap(code: str, exc: BaseException, detail: str = "") -> NaiError:
    """把底层异常包成 NaiError。detail 优先用调用方给的，否则用异常原文。"""
    text = detail or f"{type(exc).__name__}: {exc}"
    return NaiError(code, detail=text)
