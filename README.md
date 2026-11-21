# ComfyUI-M8-nai-generater

NovelAI 云端生图节点。三个节点，一件正事：把提示词送到 NovelAI 的官方接口，把图拿回 ComfyUI 的工作流里。

不做本地采样 —— 生图算力在 NovelAI 那边，这里只是把请求按官方格式拼好、把返回解开。

## 三个节点

| 节点 | 类名 | 干什么 |
| --- | --- | --- |
| **M8 NAIapi generater** | `M8_NAIapiGenerater` | 主节点。选模型、采样器、步数、CFG、尺寸、种子，出图 |
| **M8 · NAI 风格参考** | `M8_NAIStyleReference` | 把参考图打包成 Vibe（风格参考），接到主节点 |
| **M8 · NAI 精准参考** | `M8_NAIPreciseReference` | 把参考图打包成 director_reference（精准参考），接到主节点 |

参考节点是独立节点，因为它们是两套完全不同的字段、限制也不同。都接主节点的可选输入口。

## 支持矩阵

| 能力 | V3 | V4 | V4.5 | V5 |
| --- | --- | --- | --- | --- |
| 生图 | ✅ | ✅ | ✅ | ✅ |
| 风格参考（Vibe） | ✅ | ✅ | ✅ | ❌ 输入口会被摘掉 |
| 精准参考 | ❌ | ❌ | ✅ 仅 Full / Curated 非 inpaint | ❌ |
| 局部重绘模型 | ❌ | ❌ | ❌ | ❌ |

下拉里只有 9 个能直接生图的模型。另外 8 个 inpaint 版本仍在 `_MODELS` 里（`spec_of` 认得旧工作流存的 ID），但不会出现在选择列表里，选到了也会在 `execute` 开头被 `M8-NAI-009` 拦住 —— 局部重绘要配 mask，beta 没做这块。

选到 V5 时，主节点会把两个参考输入口直接摘掉，节点上写一行提示。这不是前端客气 —— 后端 `build_body` 也会拦（`M8-NAI-015`）。

风格参考和精准参考互斥，精准参考和局部重绘也互斥，撞了会报 `M8-NAI-009`。

## 密钥

密钥有两种放法：

1. **存服务端（推荐）**：把 `pst-` 开头的 Persistent API Token 填进主节点的 `token` 栏，点节点上的「保存 token 到服务端」。存好后输入框会被清空，之后留空就自动用服务端那份。文件在 `data/credentials.json`，权限 0600。
2. **直接填在节点上**：能用，但 token 明文会跟着工作流 JSON 走。分享工作流前记得清掉。

任何情况下 token 都不会出现在日志、报错和节点返回值里 —— 日志里只有掩码。

Token 在 NovelAI 官网的账号设置里生成（Settings → Account → Persistent API Token），需要付费档才能用。

## 安装

把整个目录放进 `ComfyUI/custom_nodes/` 下即可，没有第三方依赖（只用标准库 + ComfyUI 自带的 PIL/torch）。装完重启 ComfyUI，在节点菜单的 `M8 / NAI 云生图` 分类里能找到。

```bash
cd <ComfyUI>/custom_nodes
git clone https://github.com/chenr5934-tech/M8-nai-generater.git ComfyUI-M8-nai-generater
```

想改代码又不想每次重拷，可以用目录联接（Windows，改代码即时生效）：

```powershell
New-Item -ItemType Junction `
  -Path   "<ComfyUI>\custom_nodes\ComfyUI-M8-nai-generater" `
  -Target "<你的开发目录>\ComfyUI-M8-nai-generater"
```

卸掉联接时只删链接本身，别让删除操作跟到目标：

```powershell
[System.IO.Directory]::Delete("<ComfyUI>\custom_nodes\ComfyUI-M8-nai-generater", $false)
```

Linux / macOS 用 `ln -s` 同理。

## 跑测试

测试只用标准库，不需要真的连 NovelAI，也不需要 ComfyUI 在跑 —— `tests/_bootstrap.py`
用 `importlib` 把本项目挂成一个包，所以不必先装进 `custom_nodes`。

```bash
export PYTHONIOENCODING=utf-8          # Windows 控制台默认 cp936，打印中文会炸
<ComfyUI>/python/python.exe tests/smoke_import.py
<ComfyUI>/python/python.exe tests/test_params.py
<ComfyUI>/python/python.exe tests/test_wire.py
<ComfyUI>/python/python.exe tests/test_node_execute.py
<ComfyUI>/python/python.exe tests/test_reference_png.py
```

- `smoke_import.py`：三个节点都在、界面契约齐、错误码表完整、模型表项数对
- `test_params.py`：请求体逐条对着官方 SDK 的 `generateImage.ts` 断言（V3 / V4.5 / V5 各自的字段差异、参考图互斥、质量词与 UC 预设拼接）
- `test_wire.py`：ZIP 响应、V5 流式 SSE 与 MessagePack 两种封装、错误分支
- `test_reference_png.py`：参考图整理规则（精准参考强制 1024×1536 / 1536×1024）

## 协议依据

官方 Swagger 只覆盖到旧端点，V5 那套是照下面两个来源实现的，字段名逐字核对过：

- 第三方 SDK [`@7xrk/novelai-api`](https://github.com/7xrk/novelai-api) 的 `generateImage.ts` / `consts.ts` / `encodeVibe.ts`
- 从官方前端 bundle 逆向出来的 V5 协议文档（`littlewhitebox/docs/novelai-v5-product-development.md`）

## beta 的已知边界

- **精准参考的参考图必须是 1024×1536 或 1536×1024**：这条不在任何文档里，是实测出来的 —— `director_reference_images` 收到别的尺寸（896×1152、512×512 甚至 64×64）一律回 500 `Internal Server Error`，服务端不给原因。所以精准参考节点会**无条件**把图 contain 到这两个尺寸之一（横图 → 1536×1024，竖图和方图 → 1024×1536），黑底居中。风格参考不这么办：V3 的 vibe transfer 自己不挑尺寸，硬拉会把画质白白拉坏。
- **V5 流式响应是 SSE**：`/ai/generate-image-stream` 返回的是 `data: {...}` 文本行，不是第三方 SDK 里写的「4 字节长度前缀 + MessagePack」帧（2026-11 连跑五次都是 SSE）。解析端两种都认，SSE 先试。
- **局部重绘（img2img / infill）没开放**：主节点目前只发 `action: "generate"`。模型下拉里已经不放 inpaint 版本了；接图生图要另外设计 mask 输入口，留到下一版。
- **角色提示词（characterPrompts）没开放**：V4 系的多角色分区功能没有做成节点输入。
- **V4 系要预编码**：风格参考送给 V4 / V4.5 时，主节点会先逐张调 `/ai/encode-vibe` 换成官方 Vibe 编码再发（每张多一次请求、多扣一次 Anlas，这是官方客户端的做法）。V3 不走这一步，直接传图并附带 `reference_information_extracted_multiple`。

## 余额显示

主节点底部有一块余额面板，每次跑完自动刷新，打开工作流时也拉一次（多个节点共用一个 3 秒缓存）。面板做成真正的自定义 widget 参与布局，所以节点会自动长高把它装下，不会被下面那个「保存 token 到服务端」按钮压住。

一行标题 + 若干行「标签　值」。没有的项整行不出现，节点高度跟着行数走（`computeSize` 里算，只增不减）：

```
Opus · 配额剩余 46%
Anlas 余额　9,032
快速生成次数　1,200 / 1,000
到期 12-12　·　训练步数 9,127
```

标签一律写成文字，不用图标 —— 余额和次数差着钱，认错一个数就是误导。三个数各是各的，别混：

- **💎 Anlas** —— 钱包，超过 1024×1024 或 28 步才扣，按像素算钱。字段是 `anlasBalance`。
- **📅** 订阅到期日，**🎓** 剩余训练步数，透支时多一个 **⚠️**。
- **标题里的「配额剩余 N%」** 是 `usage.percent`，V5 专有的**时间恢复配额**，跟 Anlas 没关系；V3/V4 没有这个配额，`usage_percent` 为 -1 时这段直接不显示。

拿到 Anlas 字段就显示 💎，拿不到就退成 `🎯 快速生成 1,200 / 1,000`（`priority.maxPriorityActions`，只是限速通行证，耗尽后降速不扣钱），绝不把两者标成同一个东西。

数据来自 `GET image.novelai.net/user/data`，节点执行完把它塞进 `ui.nai_account`（结构化对象），前端接住重画。读不到就写「余额读取失败（原因）」，不影响出图。这个接口用的是服务端 `credentials.json` 里那份 Persistent API Token，节点 token 框里临时填的那份不会被它读取。注意这个端点在 `api.novelai.net` 上是 400，只认 `image.novelai.net`。

顺带记一笔：**`api.novelai.net` 上的 `/user/data` 和 `/user/subscription` 会回 400**（`Please refresh NovelAI.net. If using a third-party tool, update to the image URL.`），只有 `image.novelai.net` 能用。生成端点也是同一个域名。

## 目录

```
__init__.py              插件入口：合并节点表、注册密钥接口、打横幅
core/                    协议内核，不依赖 ComfyUI
  errors.py              错误码表 + NaiError
  config.py              密钥读写（0600、掩码、地址绑定）
  nai_models.py          模型/采样器/调度/尺寸/UC/质量词全表
  nai_params.py          请求体构造（三段式：基线 → V4X → V5）
  nai_client.py          HTTP、ZIP、流式帧、错误翻译
  msgpack_lite.py        纯标准库 MessagePack 解包
  image_utils.py         tensor ↔ PNG、参考图预处理
nodes/                   三个功能包，各带自己的 node.py
web/js/                  前端扩展
tests/                   静态验证
docs/ERROR-PLAYBOOK.md   每个错误码怎么修
```

## 官方地址

- 生图区：https://novelai.net/image
- V5 专页：https://novelai.net/v5
