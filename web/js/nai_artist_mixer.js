import { app } from "/scripts/app.js";
import { api } from "/scripts/api.js";

// M8 · NAI 画师串组合
//
// 这个前端只做三件事：把「抽一版」的结果显示在节点上、把满意的那串写回小词典、
// 让预设能存能读。抽卡本身在后端算（core/artist_mixer.py），前端不重复实现规则。

const NODE_NAME = "M8_NAIArtistMixer";
const NO_PRESET = "（不用预设）";
const PAD = 10;
const LINE = 16;
const FONT = 12;
const MAX_LINES = 8;

const PREVIEW_EMPTY = "还没抽。点「抽一版」随机抽一串，满意了再点「用这一版」。";

function findWidget(node, name) {
  return (node.widgets || []).find((w) => w && w.name === name);
}

function valueOf(node, name) {
  const w = findWidget(node, name);
  return w ? w.value : undefined;
}

function setValue(node, name, value) {
  const w = findWidget(node, name);
  if (!w) return false;
  w.value = value;
  return true;
}

function previewWidget(node) {
  return (node.widgets || []).find((w) => w && w.type === "m8_artist_preview") || null;
}

function promptOf(node) {
  return node._m8ArtistPrompt || "";
}

function setPrompt(node, text) {
  node._m8ArtistPrompt = String(text || "");
  layout(node);
}

// 按宽度硬切行。中日韩字符按整字宽、ASCII 按 0.55 字宽估 —— 只是给预览排版用，
// 不需要和 canvas 的真实度量完全一致。
function wrapText(text, maxWidth, fontSize) {
  const lines = [];
  let cur = "";
  let width = 0;
  for (const ch of String(text || "")) {
    if (ch === "\n") {
      lines.push(cur);
      cur = "";
      width = 0;
      continue;
    }
    const cw = /[\x00-\xff]/.test(ch) ? fontSize * 0.55 : fontSize;
    if (width + cw > maxWidth && cur) {
      lines.push(cur);
      cur = ch;
      width = cw;
    } else {
      cur += ch;
      width += cw;
    }
  }
  lines.push(cur);
  return lines.length ? lines : [""];
}

function roundRect(ctx, x, y, w, h, r) {
  const radius = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + radius, y);
  ctx.lineTo(x + w - radius, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + radius);
  ctx.lineTo(x + w, y + h - radius);
  ctx.quadraticCurveTo(x + w, y + h, x + w - radius, y + h);
  ctx.lineTo(x + radius, y + h);
  ctx.quadraticCurveTo(x, y + h, x, y + h - radius);
  ctx.lineTo(x, y + radius);
  ctx.quadraticCurveTo(x, y, x + radius, y);
  ctx.closePath();
}

function previewHeight(node, width) {
  const text = promptOf(node) || PREVIEW_EMPTY;
  const lines = wrapText(text, Math.max(80, width - PAD * 2), FONT);
  const shown = Math.min(lines.length, MAX_LINES);
  const overflow = lines.length > MAX_LINES ? LINE : 0;
  return PAD * 2 + shown * LINE + overflow;
}

function addPreviewWidget(node) {
  if (previewWidget(node)) return;

  const widget = {
    type: "m8_artist_preview",
    name: "artist_preview",
    value: null,
    serialize: false,
    options: { serialize: false },
    computeSize(width) {
      return [width, previewHeight(node, width)];
    },
    draw(ctx, wnode, width, y) {
      const text = promptOf(node) || PREVIEW_EMPTY;
      const inner = Math.max(80, width - PAD * 2);
      const height = previewHeight(node, width);
      const lines = wrapText(text, inner, FONT);

      ctx.save();
      ctx.fillStyle = "rgba(255,255,255,0.05)";
      ctx.strokeStyle = "rgba(255,255,255,0.12)";
      ctx.lineWidth = 1;
      roundRect(ctx, PAD / 2, y, width - PAD, height, 6);
      ctx.fill();
      ctx.stroke();

      ctx.textBaseline = "top";
      ctx.font = `${FONT}px monospace`;
      const shown = lines.slice(0, MAX_LINES);
      shown.forEach((line, i) => {
        // 抽卡失败/提示文案用灰一点的颜色，真提示词用亮色
        ctx.fillStyle = promptOf(node) ? "#e2e2e2" : "#8b8b8b";
        ctx.fillText(line, PAD, y + PAD + i * LINE, inner);
      });
      if (lines.length > MAX_LINES) {
        ctx.fillStyle = "#8b8b8b";
        ctx.fillText(
          `…还有 ${lines.length - MAX_LINES} 行，点「用这一版」后可完整查看`,
          PAD,
          y + PAD + MAX_LINES * LINE,
          inner
        );
      }
      ctx.restore();
      return height;
    },
    mouse() {
      return false;
    },
  };

  node.addCustomWidget(widget);
}

function layout(node) {
  const computed = node.computeSize ? node.computeSize() : null;
  const needed = computed ? computed[1] : node.size[1];
  if (needed > node.size[1] + 0.5) {
    node.setSize([node.size[0], needed]);
  }
  app.graph?.setDirtyCanvas(true, true);
}

async function request(url, body, method = "POST") {
  const init = { method, headers: {} };
  if (body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  const resp = await api.fetchApi(url, init);
  let data = null;
  try {
    data = await resp.json();
  } catch (_err) {
    data = null;
  }
  return { ok: resp.ok, data };
}

function presetName(node) {
  const raw = valueOf(node, "preset");
  return !raw || raw === NO_PRESET ? "" : String(raw);
}

function applyPresetList(node, presets) {
  const w = findWidget(node, "preset");
  if (!w) return;
  const options = [NO_PRESET, ...(presets || [])];
  w.options = w.options || {};
  w.options.values = options;
  if (!options.includes(w.value)) w.value = NO_PRESET;
}

async function refreshPresets(node) {
  const { ok, data } = await request("/m8_nai/artists/presets", undefined, "GET");
  if (!ok || !data?.ok) return;
  applyPresetList(node, data.presets);
  app.graph?.setDirtyCanvas(true, true);
}

function randomSeed() {
  // 32 位无符号；每次点按钮都换一个，连点才会连着变
  return Math.floor(Math.random() * 4294967296);
}

async function rollOnce(node) {
  // 自动换种子开着才摇新的；关掉就用节点上填的，同样的种子出同样的结果
  const auto = !!valueOf(node, "auto_seed");
  const nextSeed = auto ? randomSeed() : Number(valueOf(node, "seed") || 0);
  const nextWeightSeed = auto ? randomSeed() : Number(valueOf(node, "weight_seed") || 0);
  if (auto) {
    // 种子写回 widget，出图时 execute 用同一个种子，预览和成图才对得上
    setValue(node, "seed", nextSeed);
    setValue(node, "weight_seed", nextWeightSeed);
  }
  const body = {
    mode: valueOf(node, "mode"),
    count: valueOf(node, "count"),
    weight_mode: valueOf(node, "weight_mode"),
    weight_range: valueOf(node, "weight_range"),
    seed: nextSeed,
    weight_seed: nextWeightSeed,
    use_custom: !!valueOf(node, "use_custom"),
    custom_names: String(valueOf(node, "custom_names") || ""),
    preset: presetName(node),
  };
  const { ok, data } = await request("/m8_nai/artists/roll", body);
  if (!ok || !data?.ok) {
    setPrompt(node, `抽卡失败：${data?.error || "接口没响应"}${data?.hint ? `\n${data.hint}` : ""}`);
    return;
  }
  node._m8ArtistSource = data.source || "";
  setPrompt(node, data.prompt || "");
}

async function reweight(node) {
  const current = promptOf(node);
  if (!current) return;
  // 自动开着才换一版权重（名字不动）；关掉就固定用节点上的 weight_seed
  const auto = !!valueOf(node, "auto_seed");
  const nextWeightSeed = auto ? randomSeed() : Number(valueOf(node, "weight_seed") || 0);
  if (auto) setValue(node, "weight_seed", nextWeightSeed);
  const body = {
    prompt: current,
    weight_range: valueOf(node, "weight_range"),
    seed: nextWeightSeed,
  };
  const { ok, data } = await request("/m8_nai/artists/reweight", body);
  if (!ok || !data?.ok) {
    setPrompt(node, `赋权失败：${data?.error || "接口没响应"}`);
    return;
  }
  setPrompt(node, data.prompt || "");
}

function applyPrompt(node) {
  const current = promptOf(node);
  if (!current || current.startsWith("抽卡失败") || current.startsWith("赋权失败")) return;
  // 定稿单独存一份，不碰小词典 —— 小词典只是池子来源，两件事互不影响
  setValue(node, "pinned_prompt", current);
  app.graph?.setDirtyCanvas(true, true);
}

function clearPinned(node) {
  setValue(node, "pinned_prompt", "");
  setPrompt(node, "");
  app.graph?.setDirtyCanvas(true, true);
}

async function savePreset(node) {
  const text = String(valueOf(node, "custom_names") || "").trim() || promptOf(node);
  if (!text) return;
  const name = window.prompt("存成预设，起个名字（不带 .txt）", "");
  if (!name) return;
  const { ok, data } = await request("/m8_nai/artists/presets", { name, text });
  if (!ok || !data?.ok) {
    window.alert(`存预设失败：${data?.error || "接口没响应"}`);
    return;
  }
  applyPresetList(node, data.presets);
  setValue(node, "preset", data.name);
  app.graph?.setDirtyCanvas(true, true);
}

async function loadPreset(node) {
  const name = presetName(node);
  if (!name) return;
  const url = `/m8_nai/artists/presets?name=${encodeURIComponent(name)}`;
  const { ok, data } = await request(url, undefined, "GET");
  if (!ok || !data?.ok) return;
  setValue(node, "custom_names", String(data.text || "").replace(/\n+$/, ""));
  setValue(node, "use_custom", true);
  app.graph?.setDirtyCanvas(true, true);
}

app.registerExtension({
  name: "M8.NAIArtistMixer",

  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData?.name !== NODE_NAME) return;

    const onCreated = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = onCreated?.apply(this, arguments);
      const node = this;

      addPreviewWidget(node);

      node.addWidget("button", "抽一版", null, () => {
        rollOnce(node).catch((err) => setPrompt(node, `抽卡失败：${err}`));
      });
      node.addWidget("button", "赋权重", null, () => {
        reweight(node).catch((err) => setPrompt(node, `赋权失败：${err}`));
      });
      node.addWidget("button", "用这一版", null, () => applyPrompt(node));
      node.addWidget("button", "存为预设", null, () => {
        savePreset(node).catch((err) => window.alert(`存预设失败：${err}`));
      });
      // 定稿清空后回到正常抽卡；小词典不动
      node.addWidget("button", "清除定稿", null, () => clearPinned(node));

      // 预设换了就把内容读进小词典，省得再点一次
      const preset = findWidget(node, "preset");
      if (preset) {
        const original = preset.callback;
        preset.callback = function () {
          const r = original?.apply(this, arguments);
          loadPreset(node).catch(() => {});
          return r;
        };
      }

      refreshPresets(node).catch(() => {});
      setPrompt(node, "");
      return result;
    };

    const onConfigure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      const result = onConfigure?.apply(this, arguments);
      const node = this;
      // 抽卡结果是运行时状态，不写进工作流；重新打开时清空预览
      node._m8ArtistPrompt = "";
      refreshPresets(node).catch(() => {});
      layout(node);
      return result;
    };
  },
});
