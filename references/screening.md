# 本地专项筛查

目标是让审核员先看到值得放大的位置。默认关闭。没有可用依赖时，未配置的任务仍可逐张人审。已配置的任务缺报告时暂停，不能填一个虚假的正常结果。

## 先选适用条件

本轮使用短边至少 720 像素的 3∶4 竖幅。左右均按观看者画面，身体侧别另外写明。身体朝向、镜像、手套、板底颜色及天气由审核员对照原片确认。不要为了满足检测条件改变原片。

|配置|适用范围|实际线索及限制|
|---|---|---|
|walk|通用：S02，或采用同一朝向的 B02 试验。面向镜头略侧，画面右手持板，左手空，右靴在前|比较两踝、足尖、估计深度和空腕相对髋的前后。lead 表示前脚方向不符，须再看摆臂、肩胯与后跟。单帧无法还原完整步态。镜头侧向、坡度和遮挡可能干扰判断|
|seat|通用：B04 正面偏侧，画面右下方的手在髋后撑雪|用低位手腕和髋的关系提示 support，须看手套压痕及搭膝手。不会识别真实受力|
|seat-gold-left|特例（`scope: case-specific`，勿套用于普通游客）：同上，且本人左腕佩戴金表，画面右侧撑雪手有浅色表盘、金色表带和深色手套|支撑方向符合后才比较两腕颜色。watch 提醒核实换侧，金色拉链和肤色也可能触发。分数为色块响应，非概率。gold_locations 按画面左腕、右腕给出候选像素坐标|
|pink-edge|特例（`scope: case-specific`，勿套用于普通游客）：B09 蓝天低机位，展示饱和纯粉色板底，承重刃应接雪|排除两端后检查板下连续亮蓝色。gap 提示可能透空。阴影可能误报，白色背景下悬空可能漏报。不能用于板面视角、跳跃或其他配色|

> 通用陌生游客订单不要套用 `seat-gold-left` / `pink-edge` 等历史单案例 HSV 规则，请改用 [VLM 结构化审片](audit.md) 的七维审核协议。

## 安装与单张运行

在技能根目录用独立环境安装。实测 Windows Python 3.12。步行与坐姿用 [MediaPipe Pose Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker?tab=Python) 的静态姿态点。首次准备依赖和模型需要网络，读取样片时可断网。权重不随库发布。

```powershell
python -m venv local/screen-env
$python = "local/screen-env/Scripts/python.exe"
& $python -m pip install -r scripts/requirements-screen.txt
Invoke-WebRequest -Uri "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task" -OutFile local/pose.task
& $python scripts/screen.py S02 walk local/job/walk.png --model local/pose.task
& $python scripts/screen.py B04 seat-gold-left local/job/sample.png --model local/pose.task
& $python scripts/screen.py B09 pink-edge local/job/turn.png
```

输入为本地可信、已摆正的样片。姿态权重由代码检查 SHA-256，预期为 `5134a3aad27a58b93da0088d431f366da362b44e3ccfbe3462b3827a839011b1`。JSON 输出到标准输出。退出成功仅说明脚本正常执行。解码失败、缺模型、校验失败时应停止本次审核。

## 审核端处理

1. 可信订单可按所选套餐增加一个字段，例如单板写真组用 `"screening":{"B04":"seat-gold-left"}`。没有表的造型用 seat。仅配置符合拍摄条件的格。不要将审核规则写入生图提示词。
2. 以 [单格任务](server.md) 的 pose 和 screen_profile 为准。审核端对准备入选的文件运行脚本，将完整输出原样存入该条记录的 screen 字段。后续若裁切、编辑、重编码或改用放大图，重新出报告并复审。
3. check 表示该项没有触发警报。flag 表示有疑点，查看 evidence、flags 和 repair_suggestions。uncertain 表示无法判读，先检查配置与遮挡。每种状态都需逐项人工确认。报告与审核记录仅由受信任的服务写入，脚本核对散列及字段，无法鉴别伪造的审核者。
4. 真实缺陷保留问题版并退回。先修方向和接触关系，再修饰物。返修提示仅是建议，核对原片与当次授权后使用。对误报或证据不足但人工可以核验的照片，在记录顶层写 manual_resolution，例如“放大右侧撑雪手可见金表，左侧反光来自拉链”。无法确认时不追加 accepted 记录。禁止靠填写理由放行真实缺陷。
5. 各项仍要独立评估本人相似度、肤质、表情、头颈比例、环境、装备一致性及质感。报告只在本地留档，图像路径、脸部资料和个案报告不进公共仓库。

## 下一批怎样验证

冻结代码与配置，先由看图者在不看脚本结果的情况下记下本张应检查什么、是否出错以及具体位置。每个新人物分组保存，旧图重采样不得充当新人物。用同一批图复查时按缺陷分别记录命中、误报、漏报、转人工和错误配置。修订规则后留一批新图再测。当前 [第五轮记录](../PROGRESS.md) 仅覆盖开发样例。
