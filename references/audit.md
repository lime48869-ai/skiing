# 结构化视觉审片与自动返修路由（VLM Audit 规范）

面向自动化编排流水线（如 Qwen-VL / Gemini / GPT 视觉审核节点）。程序化像素/关键点脚本（`screen.py`、`portrait.py`）仅覆盖有限特定模板，**通用陌生用户全量质检必须由多模态视觉模型按本规范逐项审核，并在超限或疑点时转人工复核**。

## 七维审核清单（Rubric）

|维度键名|检查内容|一票否决（必须退回返修）条件|
|---|---|---|
|identity_face|五官、眉眼、鼻翼、唇形、脸宽、纵向比例与下颌轮廓；原片遮眼/侧脸时只验可见部分|明显换脸、自动瘦脸拉尖下巴、男性塑料磨皮、或混入合影旁人脸|
|glasses_accessories|近视眼镜（框形/透明镜片）、腕表/袖标身体侧别、雪镜佩戴位置|擅自去掉近视眼镜、雪镜与眼镜穿模、腕表换侧或左右复制两块|
|body_clothing_volume|头肩比例、去自拍探头、体型与宽松厚重雪服体积感|刻意拉长脖子、把厚雪服/偏胖体型强行修瘦、明显头身失调|
|pose_gravity_contact|动作符合卡片要求、重心自然、手脚接触压痕、步态不顺拐|单板失重斜浮、握持手未承重、顺拐、整板悬空喷雪、动作退化为僵站|
|gear_bindings_poles|单板两扣同面/脱板靴无多余绑带；双板平行不交叉、两杖延至雪篮与短金属尖|脱板靴子长出绑带、双板交叉、雪杖止于雪篮无尖、多手/多杖/穿腿|
|background_crowd_clean|游客与多余雪具清理、雪面山脊自然重建、主光与影子方向一致|残留路人肢体/雪板、双太阳矛盾光源、天空均匀撒伪造白点|
|aesthetic_lighting_4k|构图留白、模板风格高级感；最终交付前核验分辨率达标（最低 4K，长边 ≥ 3840）|帽顶/板端/靴尖被硬裁、画质糊脸或最终交付未达最低 4K 门槛|

## `vlm_audit` JSON 协议（可被 `packet.py` 强校验）

当 `order.json` 设置 `"require_vlm_audit": true` 时，每条 `accepted.json` 记录必须附带 `vlm_audit` 对象：

```json
{
  "version": 1,
  "pose": "B03",
  "sha256": "与当格入选文件完全一致的小写 SHA-256",
  "reviewer_model": "qwen2.5-vl-72b",
  "verdict": "pass",
  "checks": {
    "identity_face": "pass",
    "glasses_accessories": "pass",
    "body_clothing_volume": "pass",
    "pose_gravity_contact": "pass",
    "gear_bindings_poles": "pass",
    "background_crowd_clean": "pass",
    "aesthetic_lighting_4k": "pass"
  },
  "unverifiable": ["原片雪镜覆眼，眼部不可验"],
  "issues": [],
  "human_review_required": false
}
```

- 每个维度取值为 `"pass"`、`"fail"` 或 `"unverifiable"`。
- 任意维度为 `"fail"` 时，`verdict` 必须为 `"rework"`，禁止写入 `accepted.json`，由编排端另行构造定向返修指令（问题版在先，正脸、侧面、全身依次在后，仅改缺陷部位）。
- **返修预算与兜底**：单格最多自动定向返修 **2 次**（合计最多 3 版）；仍未通过则标记 `escalate_human` 或按授权切换更稳妥的兼容动作卡，避免死循环消耗 API 额度。
- **分辨率分层**：L1 样片阶段允许以生图 API 原生尺寸快速审片；审片通过后进入 L2 超分（目标**最低 4K**：3∶4 至少 `2880×3840`，若原图已高于 4K 则原样保留不降采样）与 L3 非面部局部细化，最终由 `grid.mjs` 完成 9 张 ≥4K 单图 + 九宫格校验导出。


## 通过与升级

- `packet.py` 校验审核数据。它不调用审片模型，不负责自动返修或鉴权。审核记录由可信服务写入。即使未强制 VLM，主动提交的失败报告也不得忽略。
- 七项全不可验时退回。出现不可验维度需写出具体项目和理由。弱脸环境片的 identity_face 应填写 unverifiable，禁止宣称正脸通过。该单项可在已说明限制时保留。其他不可验项或 human_review_required 为真，须附独立人工记录。人工明确拒绝时一律阻止。
- 人工记录示例为 `"human_review":{"decision":"accepted","reviewer":"内部审核员编号","sha256":"入选文件摘要","reason":"说明疑点、复核证据及不可验范围"}`。记录属于入选条目，不能由绘图端自行签发。
- 导出时区分原生生成、插值、模型超分和局部融合。输入大图尺寸仅证明输入大小。以原尺寸回看脸、纹理、轮廓和边界，保留未经生成式超分的基线。
