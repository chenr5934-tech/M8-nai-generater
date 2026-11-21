/**
 * M8 · NAI 精准参考 —— 前端。
 *
 * 同样只负责上色。这个节点只在 V4.5 Full / Curated 下有意义，
 * 而且和风格参考互斥 —— 这两条都由主节点在拼请求体时挡下来，
 * 因为只有那里同时知道模型和手上有没有另一份参考。
 */

import { app } from "/scripts/app.js";

const NODE_NAME = "M8_NAIPreciseReference";

app.registerExtension({
  name: "M8.NAIPreciseReference",

  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== NODE_NAME) return;

    const onNodeCreated = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = onNodeCreated?.apply(this, arguments);

      if (this.color === undefined) {
        this.color = "#2f8f9d";
        this.bgcolor = "#122a2e";
      }

      return result;
    };
  },
});
