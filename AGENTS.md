# ComfyUI-M8-nai-generater

NovelAI 云生图节点包。协议依据、目录结构、安装与用法都在 `README.md`，
这份文件只写改代码时要守的规矩。

## 硬约束

**不引入三方依赖。** 只用标准库，加上 ComfyUI 自己就有的 `torch` / `numpy` / `PIL`。
这个包要能直接丢进任何一份 ComfyUI 里跑起来，不要让人先 `pip install`。

**协议字段以实测为准。** `core/nai_models.py` 和 `core/nai_params.py` 里每一个字段名、
默认值、模型判定，都有出处（第三方 SDK、官方前端 bundle 逆向文档、或对
`image.novelai.net` 的真实请求）。改之前先确认新值有据可查，别照着记忆改。
`tests/test_params.py` 就是这份协议的回归锁。

**错误码要登记。** 每条对外失败路径都得有 `M8-NAI-NNN`，并在
`docs/ERROR-PLAYBOOK.md` 里逐行对得上。底层异常（`URLError` / `HTTPError` /
`JSONDecodeError`）必须在 `core/nai_client.py` 里包成 `NaiError` 再抛出，
原始响应文本进 `detail`。

**密钥不落工作流。** token 只存 `data/credentials.json`（0600），日志和报错一律走
`mask_key()` 掩码。节点上的明文框只是给临时用，不写进任何持久化文件。

## 前端

`web/js/` 里的三个文件不许改节点 widget 的顺序、不许改 `widget.name`
（工作流按索引存 `widgets_values`，动了旧工作流就错位）。要改显示名用
`widget.label`。

参考输入口（`style_ref` / `precise_ref`）是按模型动态增删的。改那段逻辑必须保住
两件事：`_m8Syncing` 重入锁（摘口会再触发 `onConnectionsChange`，不挡就栈溢出），
以及摘口前先 `disconnectInput`。

## 测试

全部在项目内跑，不需要装进 ComfyUI —— `tests/_bootstrap.py` 用 `importlib`
把本项目挂成一个包。

```bash
export PYTHONIOENCODING=utf-8          # Windows 控制台默认 cp936，中文会炸
<ComfyUI>/python/python.exe tests/smoke_import.py
<ComfyUI>/python/python.exe tests/test_params.py
<ComfyUI>/python/python.exe tests/test_wire.py
<ComfyUI>/python/python.exe tests/test_node_execute.py
<ComfyUI>/python/python.exe tests/test_reference_png.py
```

`test_node_execute.py` 覆盖整条 `execute` 链路（只把网络那层换成替身）。
前端改完用 `node --check`（先把 `.js` 复制成 `.mjs`，Node 会按 CommonJS 解析 `.js` 而报错）。
