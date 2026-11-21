"""插件内核：错误码、日志、密钥、协议、图像转换。

这里没有任何 ComfyUI 的 import —— core 层要能在纯 Python 环境里跑起来，
测试脚本才有办法在没有 ComfyUI 的机器上验证协议构造。
"""

__all__ = [
    "config",
    "errors",
    "image_utils",
    "log",
    "msgpack_lite",
    "nai_client",
    "nai_models",
    "nai_params",
    "paths",
    "types",
]
