/**
 * M8 · NAI 风格参考 —— 前端。
 *
 * 节点本身没什么可交互的，只做两件事：给个颜色好认，以及把「挑哪些图」的道理写在标题下面。
 * 真正的限制（V5 用不了）在主节点那边判断 —— 那里能看见模型选的是什么。
 */

import { app } from "/scripts/app.js";

const NODE_NAME = "M8_NAIStyleReference";

app.registerExtension({
  name: "M8.NAIStyleReference",

  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== NODE_NAME) return;

    const onNodeCreated = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = onNodeCreated?.apply(this, arguments);

      // 只首次上色：已经存过颜色的工作流不该被覆盖
      if (this.color === undefined) {
        this.color = "#7a5cc4";
        this.bgcolor = "#241c38";
      }

      return result;
    };
  },
});
