/**
 * M8 NAIapi generater —— 前端辅助。
 *
 * 只做四件事，一件都不多：
 *   1. 参考输入口按模型和连线状态自动增减：
 *      - 选到 V5 → 两个口都摘掉（服务端也会拦，这里是为了让人当场看见）
 *      - 风格参考和精准参考互斥 → 一个连上了，另一个口直接摘掉
 *   2. 尺寸预设和宽高两个输入框联动
 *   3. 加一个「把 token 存到服务端」的按钮
 *   4. 节点底部一块余额面板（档位 / 免费额度 / Anlas / 到期 / 训练步数）
 *
 * 绝不动 widgets 的顺序，也绝不改 widget 的 name —— 工作流文件按名字存值，
 * 改了名字等于把别人存好的参数全清零。
 */

import { app } from "/scripts/app.js";
import { api } from "/scripts/api.js";

const NODE_NAME = "M8_NAIapiGenerater";

/** 输入口名字和类型，type 要和后端 core/types.py 里的常量逐字一致。 */
const STYLE_INPUT = { name: "style_ref", type: "M8_NAI_STYLE" };
const PRECISE_INPUT = { name: "precise_ref", type: "M8_NAI_PRECISE" };

/** 与后端 core/nai_models.py 的 SIZE_PRESETS 同表。改一边必须改另一边。 */
const SIZE_TABLE = {
  "竖版 832×1216": [832, 1216],
  "横版 1216×832": [1216, 832],
  "方版 1024×1024": [1024, 1024],
  "大竖 1024×1536": [1024, 1536],
  "大横 1536×1024": [1536, 1024],
  "大方 1472×1472": [1472, 1472],
  "壁纸竖 1088×1920": [1088, 1920],
  "壁纸横 1920×1088": [1920, 1088],
  "小竖 512×768": [512, 768],
  "小横 768×512": [768, 512],
  "小方 640×640": [640, 640],
};

const V5_HINT = "V5 模型不支持风格/精准参考，输入口已关闭";
/** 余额面板固定高度。做成真 widget 后，litegraph 自己会把节点撑到够高。 */
/** 余额面板：上内边距 + 每行高。行数跟着数据变，节点高度也就在 computeSize 里跟着变。 */
const ACCOUNT_PAD = 12;
const ACCOUNT_ROW = 16;
/** V5 提示占的高度，接在余额面板下面。 */
const HINT_HEIGHT = 18;
/** 余额是只读信息，多个节点同时问一次就够，别把接口打穿。 */
const ACCOUNT_TTL = 3000;

function findWidget(node, name) {
  return (node.widgets || []).find((w) => w.name === name);
}

function isV5(node) {
  const widget = findWidget(node, "model");
  return String(widget?.value ?? "").includes("nai-diffusion-5");
}

function slotIndex(node, name) {
  return (node.inputs || []).findIndex((input) => input.name === name);
}

/** 摘掉一个输入口；连着的话先断线，免得留下悬空 link。 */
function dropInput(node, name) {
  const index = slotIndex(node, name);
  if (index < 0) return false;

  const slot = node.inputs[index];
  if (slot?.link != null) {
    try {
      node.disconnectInput(index);
    } catch (error) {
      console.warn("[NAI] 断开输入失败：", error);
    }
  }
  node.removeInput(index);
  return true;
}

function ensureInput(node, name, type) {
  if (slotIndex(node, name) >= 0) return false;
  node.addInput(name, type);
  return true;
}

/** 圆角矩形路径。新版 Chromium 有 ctx.roundRect，这里自己写一份免得挑环境。 */
function roundRect(ctx, x, y, width, height, radius) {
  const r = Math.min(radius, width / 2, height / 2);
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + width, y, x + width, y + height, r);
  ctx.arcTo(x + width, y + height, x, y + height, r);
  ctx.arcTo(x, y + height, x, y, r);
  ctx.arcTo(x, y, x + width, y, r);
  ctx.closePath();
}

/**
 * 参考口的增减：V5 全摘；风格与精准互斥，谁连着谁留下。
 *
 * 三个条件写成一个表达式是为了「两个都连着」时只摘一个：
 * 那种情况（加载旧工作流）默认保留风格参考，摘掉精准参考。
 */
function syncReferenceInputs(node) {
  if (node._m8Syncing) return false;
  node._m8Syncing = true;

  let changed = false;
  try {
    const v5 = isV5(node);
    const styleIndex = slotIndex(node, STYLE_INPUT.name);
    const preciseIndex = slotIndex(node, PRECISE_INPUT.name);
    const styleOn = styleIndex >= 0 && node.inputs[styleIndex].link != null;
    const preciseOn = preciseIndex >= 0 && node.inputs[preciseIndex].link != null;

    const wantStyle = !v5 && (!preciseOn || styleOn);
    const wantPrecise = !v5 && !styleOn;

    if (!wantStyle) changed = dropInput(node, STYLE_INPUT.name) || changed;
    if (!wantPrecise) changed = dropInput(node, PRECISE_INPUT.name) || changed;
    if (wantStyle) changed = ensureInput(node, STYLE_INPUT.name, STYLE_INPUT.type) || changed;
    if (wantPrecise) changed = ensureInput(node, PRECISE_INPUT.name, PRECISE_INPUT.type) || changed;
  } finally {
    node._m8Syncing = false;
  }

  if (changed) app.graph?.setDirtyCanvas(true, true);
  return changed;
}

/** 预设选了具体尺寸就把宽高两个框一起改掉；选「自定义」则原样留着让人自己填。 */
function applySizePreset(node, presetName) {
  const size = SIZE_TABLE[presetName];
  if (!size) return;

  const widthWidget = findWidget(node, "width");
  const heightWidget = findWidget(node, "height");
  if (widthWidget) widthWidget.value = size[0];
  if (heightWidget) heightWidget.value = size[1];
  app.graph?.setDirtyCanvas(true, true);
}

// ---------------------------------------------------------------- 余额面板

function fmtNumber(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return String(value ?? "?");
  return number.toLocaleString("en-US");
}

function shortDate(seconds) {
  const date = new Date(Number(seconds) * 1000);
  if (Number.isNaN(date.getTime())) return "?";
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${month}-${day}`;
}

/**
 * 把 /m8_nai/account（或节点执行完带回来的 ui.nai_account）拆成几行「标签 + 数值」。
 *
 * 数据只摆后端给的东西，不自己换算百分比 —— usage.percent 到底是「已用」还是
 * 「剩余」没有可靠出处，宁可少写一句也不写错。
 */
function accountRows(raw) {
  // 一律写文字标签，不用图标 —— 「余额」和「次数」差着钱，认错一个数就是误导。
  if (raw === undefined || raw === null) {
    return { rows: [{ label: "", value: "余额：等待刷新…" }], tone: "#9a9a9a" };
  }
  if (typeof raw === "string") {
    return { rows: [{ label: "", value: raw }], tone: "#9a9a9a" };
  }
  if (!raw.ok) {
    return { rows: [{ label: "", value: `余额读取失败：${raw.error || "未知原因"}` }], tone: "#d98a8a" };
  }

  const rows = [];
  const tier = raw.tier_label || "?";
  let head = raw.active === false ? `${tier}（已过期）` : tier;
  const usage = Number.isFinite(raw.usage_percent) && raw.usage_percent >= 0 ? raw.usage_percent : null;
  if (usage !== null) head += ` · 配额剩余 ${usage}%`;
  rows.push({ label: "", value: head });

  // Anlas 是钱包，快速生成次数只是限速通行证，两个都摆出来、各带各的名字。
  if (raw.anlas !== null && raw.anlas !== undefined) {
    rows.push({ label: "Anlas 余额", value: fmtNumber(raw.anlas) });
  }
  if (raw.priority) {
    const cap = raw.priority_max ? ` / ${fmtNumber(raw.priority_max)}` : "";
    rows.push({ label: "快速生成次数", value: `${fmtNumber(raw.priority)}${cap}` });
  }
  const tail = [];
  if (raw.expires_at) tail.push(`到期 ${shortDate(raw.expires_at)}`);
  if (raw.steps_left) tail.push(`训练步数 ${fmtNumber(raw.steps_left)}`);
  if (tail.length) rows.push({ label: "", value: tail.join("　·　") });
  if (raw.is_negative) rows.push({ label: "", value: "已透支，这次扣的是 Anlas" });

  return { rows, tone: raw.active === false ? "#d9b58a" : "#e6e6e6" };
}

/** 所有节点共用一份余额结果，短时间内不重复请求。 */
let accountCache = { at: 0, payload: null };
let accountInflight = null;

/** 余额行数变了就把节点撑高。只增不减，用户自己拉高的节点不会被压回去。 */
function growToFit(node) {
  const needed = node.computeSize?.()[1] ?? node.size[1];
  if (needed > node.size[1] + 0.5) node.setSize?.([node.size[0], needed]);
}

async function refreshAccount(node, { force = false } = {}) {
  try {
    let payload;
    if (!force && accountCache.payload && Date.now() - accountCache.at < ACCOUNT_TTL) {
      payload = accountCache.payload;
    } else {
      accountInflight = accountInflight || api.fetchApi("/m8_nai/account").then((r) => r.json());
      payload = await accountInflight;
      accountInflight = null;
      accountCache = { at: Date.now(), payload };
    }
    node._naiAccount = payload;
  } catch (error) {
    accountInflight = null;
    node._naiAccount = { ok: false, error: String(error?.message ?? error) };
  }
  // 行数跟着数据变（有没有 Anlas、有没有次数），拿回结果后把节点撑到够高。
  growToFit(node);
  app.graph?.setDirtyCanvas(true, true);
}

/**
 * 做成真正的自定义 widget，而不是在 onDrawForeground 里按坐标手画。
 *
 * 手画的问题：widget 是在 onDrawForeground 之后绘制的，最后那个按钮一直顶到
 * 节点底边，画上去必被压住 —— 改坐标没用，得让布局引擎自己腾地方。
 * 自定义 widget 参与 computeSize，节点会因此长高，按钮也自然往上让。
 */
function addAccountWidget(node) {
  node.addCustomWidget({
    type: "nai_account",
    name: "nai_account",
    value: null,
    serialize: false,
    options: { serialize: false },

    computeSize(width) {
      const { rows } = accountRows(node._naiAccount);
      const body = ACCOUNT_PAD + rows.length * ACCOUNT_ROW;
      return [width, body + (isV5(node) ? HINT_HEIGHT : 0)];
    },

    draw(ctx, widgetNode, width, y) {
      const { rows, tone } = accountRows(widgetNode._naiAccount);
      const pad = 10;
      const boxW = Math.max(80, width - pad * 2);
      const body = ACCOUNT_PAD + rows.length * ACCOUNT_ROW;
      const boxH = body - 4;

      ctx.save();

      // 面板底：半透明圆角块 + 极细描边，跟官方那块一个意思
      roundRect(ctx, pad, y + 2, boxW, boxH, 10);
      ctx.fillStyle = "rgba(255,255,255,0.055)";
      ctx.fill();
      ctx.strokeStyle = "rgba(255,255,255,0.12)";
      ctx.lineWidth = 1;
      ctx.stroke();

      ctx.textBaseline = "alphabetic";
      let cursor = y + ACCOUNT_PAD + 10;
      rows.forEach((row, index) => {
        if (!row.label) {
          ctx.font = index === 0 ? "13px sans-serif" : "11px sans-serif";
          ctx.fillStyle = index === 0 ? tone : "#b6b6b6";
          ctx.fillText(row.value, pad + 10, cursor, boxW - 20);
        } else {
          // 标签灰、数值亮，一眼能看出哪个数是钱、哪个数是次数
          ctx.font = "11px sans-serif";
          ctx.fillStyle = "#8b8b8b";
          const labelText = `${row.label}　`;
          ctx.fillText(labelText, pad + 10, cursor);
          const offset = ctx.measureText(labelText).width;
          ctx.fillStyle = "#eaeaea";
          ctx.fillText(row.value, pad + 10 + offset, cursor, boxW - 20 - offset);
        }
        cursor += ACCOUNT_ROW;
      });

      if (isV5(widgetNode)) {
        ctx.font = "12px sans-serif";
        ctx.fillStyle = "#e8813a";
        ctx.fillText(V5_HINT, pad + 4, y + body + 13, boxW - 8);
      }

      ctx.restore();
    },

    mouse() {
      return false;
    },
  });
}

// ------------------------------------------------------------------ token

async function saveToken(node) {
  const token = String(findWidget(node, "token")?.value ?? "").trim();
  if (!token) {
    alert("token 是空的。先把这个框填上，再点保存。");
    return;
  }

  try {
    const response = await api.fetchApi("/m8_nai/credentials", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token }),
    });
    const data = await response.json();

    if (!response.ok || !data.ok) {
      alert(`保存失败：${data.error || response.status}\n${data.hint || ""}`);
      return;
    }

    // 存好之后把框清空：明文留在工作流里就失去意义了
    const tokenWidget = findWidget(node, "token");
    if (tokenWidget) tokenWidget.value = "";
    app.graph?.setDirtyCanvas(true, true);

    // 后端 set_token 直接回掩码字符串；万一将来改成对象，这里也认
    const masked = typeof data.masked === "string" ? data.masked : data.masked?.novelai || "";
    alert(
      `已保存到服务端${masked ? `（${masked}）` : ""}。\n输入框已清空，之后留空就自动用它。`,
    );
    refreshAccount(node, { force: true });
  } catch (error) {
    alert(`保存失败：${error?.message ?? error}`);
  }
}

// ------------------------------------------------------------------ 注册

app.registerExtension({
  name: "M8.NAIapiGenerater",

  /**
   * 每次这个节点跑完，后端会在 ui.nai_account 里带回当次账户信息。
   * 在这里接住它，直接写到对应节点的 _naiAccount 上，下一帧重画就更新了。
   */
  async setup() {
    api.addEventListener("executed", ({ detail }) => {
      const payload = detail?.output?.nai_account;
      if (!payload) return;

      const graph = app.graph;
      const node = (graph?._nodes || []).find((item) => String(item.id) === String(detail.node));
      if (!node) return;

      node._naiAccount = Array.isArray(payload) ? payload[0] : payload;
      growToFit(node);
      graph?.setDirtyCanvas?.(true, true);
    });
  },

  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== NODE_NAME) return;

    const onNodeCreated = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = onNodeCreated?.apply(this, arguments);
      const node = this;

      // 1) 模型换了就同步参考口
      const modelWidget = findWidget(node, "model");
      if (modelWidget) {
        const original = modelWidget.callback;
        modelWidget.callback = function () {
          const out = original?.apply(this, arguments);
          syncReferenceInputs(node);
          return out;
        };
      }

      // 2) 尺寸预设联动
      const presetWidget = findWidget(node, "size_preset");
      if (presetWidget) {
        const original = presetWidget.callback;
        presetWidget.callback = function (value) {
          applySizePreset(node, value);
          return original?.apply(this, arguments);
        };
        // 新建节点时先按默认预设把宽高摆正
        applySizePreset(node, presetWidget.value);
      }

      // 3) 连线变化时重算互斥：连上风格就把精准口摘掉，反过来也一样
      const originalConnections = node.onConnectionsChange;
      node.onConnectionsChange = function () {
        const out = originalConnections?.apply(this, arguments);
        syncReferenceInputs(this);
        return out;
      };

      // 4) token 存服务端
      node.addWidget("button", "保存 token 到服务端", null, () => saveToken(node));

      // 5) token 框尽量做成密文。拿不到 inputEl 就算了，别为这个崩掉整个节点。
      try {
        const tokenWidget = findWidget(node, "token");
        if (tokenWidget?.inputEl) {
          tokenWidget.inputEl.type = "password";
          tokenWidget.inputEl.autocomplete = "off";
        }
      } catch (error) {
        console.warn("[NAI] token 框没能改成密文：", error);
      }

      // 6) 余额面板：加在按钮下面，作为最后一个 widget 参与布局
      node._naiAccount = null;
      addAccountWidget(node);

      syncReferenceInputs(node);
      refreshAccount(node);

      // 加了 widget 之后重新量一次，节点才会长到装得下
      try {
        node.setSize(node.computeSize());
      } catch (error) {
        console.warn("[NAI] 节点尺寸没算出来：", error);
      }
      return result;
    };

    // 读工作流时也要对一遍：存盘时是 V5、参考口已被摘掉的情况很常见
    const onConfigure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      const result = onConfigure?.apply(this, arguments);
      syncReferenceInputs(this);
      refreshAccount(this);
      return result;
    };
  },
});
