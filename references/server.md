# 服务器试点与换模型验收

## 现有实现的边界

摄影人员选原片与角色，确认是否允许更换服装、天气和场景。可信服务端保存订单、保持项、授权记录和审核结果。模型只提交格位。固定套餐甚至可以直接用队列，不必多调用一个语言模型。此处提供离线工具和调用约定，尚无鉴权网页、付费模型适配器、GPU 推理服务、自动识脸或自动发片。

- 调度可选 [Qwen-Agent](https://github.com/QwenLM/Qwen-Agent) 或能调工具的 [DeepSeek 对话接口](https://api-docs.deepseek.com/zh-cn/guides/thinking_mode/)。两者无需串联。注册 [工具参数](tool.json)，用适配层提取函数名和参数。服务端只调用下方 build 函数，拒绝模型传入的命令、路径、订单或审核结果。只回传状态和格位给调度端。
- 图像端独立选择支持多参考图编辑的引擎。可对照 [千问图像 API](https://help.aliyun.com/zh/model-studio/qwen-image-generation-and-editing-api-reference)、[可自部署的 Qwen-Image-Edit](https://github.com/QwenLM/Qwen-Image) 和 [OpenAI 图像编辑](https://developers.openai.com/api/docs/guides/image-generation)。供应商名称不等同于固定模型、版本或部署区域。适配器必须先检查参考图上限、顺序、画幅及编辑能力，不得静默丢图。无法满足时转人工。
- 质检最初由能看图的人执行。可先让视觉模型标出疑点，再与人工答案比对。程序不从图像散列或生成成功推断长相、重心或美感。未验证的自动评分不可代替确认。

## 本地复现

Python 3.9+ 标准库负责计划，建单和验收还需 Node 22+ 与 sharp 解码原片并查重。从技能目录执行 `npm ci`。每个测试订单用独立的非公开文件夹，内含原片、获准使用的造型和动作参考。示例均为示意文件名。

```json
{
  "gear": "board", "layout": "portrait", "blue_sky": true,
  "template": "trendy-wide-snow", "face_visibility": "clear_front",
  "require_vlm_audit": false,
  "beauty": "轻修",
  "sources": {"face_front": "front.jpg", "face_side": "side.jpg", "full_body": "body.jpg"},
  "outfit": "outfit.png",
  "pose_refs": {"B04":"pose.png"},
  "lock": "按原片保留发型、镜带、外套和靴色，手表佩戴在本人左腕",
  "directions": {"B04":"面向画面右侧，右下撑雪手有表，左侧搭膝手无表。"}
}
```

正式订单传三张不同的实拍主图和 `face_visibility`。拒绝旧的 `source` 字段。补充照见 [建单要求](intake.md)。`layout: "single"` 仅生成一张，传 pose 并请求格位 1，滑行需显式 `motion: true`。custom 接受九个不同的 poses。motion、series 套餐表示同意滑行，明确禁用则拦截。可用 `require_vlm_audit: true` 启用 [七维检查](audit.md)。上线前确认真实服务端已经配置审核节点。

首格前按引擎容量填写整数 `max_reference_images`。返回 `max_references_needed` 计入主图、补充、造型、对应动作图和后续中心格。单独返修还需为问题版留位，至少四个位置。容量不足换兼容端或转人工，严禁静默截掉照片。图像内容与角色是否匹配依赖可信审核端，服务只检查文件、解码及完全相同的像素。

将此配置放在 `local/job/order.json`，另建 `accepted.json` 初值为 `[]`。保持项、方向和路径由服务端模板或审核员填写，不能直接拼入未经核对的顾客自由文本。档位为原貌、轻修、加强，仅改变肤色与瑕疵处理建议。默认选轻修。对参考质量差或遮挡严重的面部优先补拍，保留原貌。

```text
python scripts/packet.py local/job local/job/order.json local/job/accepted.json 5
```

在 Python 服务进程中将 scripts 加到模块路径后，直接使用 `from packet import build` 和 `build(order, accepted, arguments, job_directory)`。arguments 是从工具调用解析的对象，例如 `{"slot":5}`。构造请求后，仅把 prompt 与 references 顺序对应的图像交给获准的绘图端，review_only 留给审核端。提交前重核文件散列。按系列、格位、提示词散列、模型版本和尝试编号去重，超时先查任务状态。服务端需自行实现并发锁、持久化、重试预算和凭据管理。

人工确认中心格本人特征、动作、造型与构图通过后，由受信任的审核端向数组追加一条记录，如下。后续每格同理。不能核验或模板不符时不追加。审核员可拒绝而无需拼满九张。

```json
{"slot":5,"series":"取自当次任务","file":"selected.png","sha256":"入选文件的 SHA-256 小写十六进制","review":"accepted","person_ok":true,"gear_ok":true,"pose_ok":true}
```

重跑时按 5、1、2、3、4、6、7、8、9 串行。每格重新引用原片，其余格附获准中心图作风格参考。系列包含参考文件、计划代码和动作库的散列，版本变化会阻止沿用旧审核。部署时固定代码快照和换行格式，避免批次中途换版。散列只查变更，不能证明审核者身份。新卡若要求特定侧别，写明身体侧、画面侧、动作角色及另一侧应为空。

### 固定版本与恢复

用 `python scripts/pin.py local/job/runtime` 在可信仓库内创建一次性运行副本，再用 `python local/job/runtime/scripts/packet.py local/job local/job/order.json local/job/accepted.json 5` 建单。后续所有格、verify 和 grid.mjs 使用同一副本。不要执行用户上传的脚本。生产服务应将运行副本放在与上传分离的只读目录，并固定 Node、Python 与依赖版本。脚本不会安装依赖。规则按统一 LF 计算，原片仍逐字节核对。系列版本改变时不沿用旧审核。

仅已有历史订单可用 `python scripts/pin.py local/archive8 --round8` 从本仓库固定旧提交恢复第八轮复核环境，按当时三个文件的实际末行还原换行，再执行旧副本的 verify。该历史副本只用于回看旧订单，禁止接收新单或由调度模型指定版本。

### 三格滑行套餐

可信订单设置 `"layout":"series"`，保留原有 gear 分类及中心格优先顺序。原 portrait、motion 布局不变。单板按生成顺序在第 5、1、9 格安排 B09、B11、B10，双板为 S09、S11、S12。双板包含日光到山脊逆光的变化，仅在原景符合或获准设计时使用。blue_sky 为真时 S12 采用渐变蓝天与低太阳，避免叠加相冲突的日光方向。若只允许同一光线，可使用原运动组。切换套餐须重新核对动作参考、方向和筛查配置。

审片时把参考顺序、领先脚及本人袖标侧别保存在可信订单中。B09 的 pink-edge 仅适配特定配色和视角，不给 B11 自动套用。滑行时雪镜遮眼，勿启用正脸测量。当前代码没有自动判断双杖结构的功能。

### 单板方向草稿

仅在开单前运行 `python scripts/series.py --lead 左` 或 `python scripts/series.py --lead 右`。输出可填入 `directions` 的九个键值，适用 board + series、常规绑带软靴和 [指定拍摄方向](prompting.md#三视角原片的九格对照)。领滑脚由原片、用户或授权设计确定，无法从拿板时的迈步推断。按真实装备、表情和背景修改后再冻结订单。不要将相反方向的旧文字和新草稿拼在一起。未使用造型图或姿势参考时省略 outfit 和 pose_refs。

基础任务中的 prompt_sha256 只覆盖基础提示词。遇到补充文字或返修，另存实际提示词、按请求排列的参考文件和各自散列，标记对应的原格位与问题版。返修时问题版在先、原片在后，明确各图用途。实际请求变化也要更新重试去重依据。verify 只复核订单和入选记录，不能证明供应商收到哪段提示词。

### 九格导出

在可信、无人同时写入的订单目录完成逐张审核。保留 order.json 和 accepted.json。运行下列命令，末尾可再传 Python 可执行文件路径。

```text
node scripts/grid.mjs local/job local/job/delivery
```

脚本先执行 packet.py verify，再按格号从左上到右下排序。只接收同尺寸、正向、单帧、8 位 RGB、3∶4 的 PNG，单格上限 1 亿像素，整幅含缝不能超过 4 亿像素。5760×7680 的九张输入会超过整图上限，需另备小版用于拼图并单独复核。任何一格发生替换或解码像素重复都中止。输出目录须为新目录，父目录已存在。中断后保留现场，使用其他目录重跑。

- 01.png 至 09.png 为单片，默认执行**最低 4K 交付门槛（短边至少 2880，长边至少 3840）**：不足 4K 时以 Lanczos3 等比插值至 2880×3840，**原生已达或高于 4K（如 3072×4096、3840×5120）时原样保留不降采样**。快速本地预览可传 `--preview`（短边 1536）或 `--min-short N`。manifest.json 中分别标明 `original`、`delivered`、`exportMethod`、`inputMeets4k` 与 `meets4kMinimum`，严禁混淆插值与原生分辨率。
- 九宫格.png 使用原始尺寸及窄黑缝，不裁切。解码后逐格核验 RGB。九宫格预览.jpg 供快速浏览。
- 最后写出 manifest.json，记录系列、门槛尺寸与文件散列。缺清单的目录不可交付。清单仅内部使用。交付前仍需目视复核和发布授权。

### 可选的本地筛查与整套复核

单人清晰正脸可另选 [面部比例和领口检查](portrait.md)。例如添加 `"portrait_checks":{"C01":"visible","B04":"dark-collar"}`。面部与动作报告分开保管，疑点分别写复核依据。仅授权的审核端读取原片和人脸测量数据。

订单可增加 [专项筛查配置](screening.md)，仅向审核端传递任务的 screen_profile。开启后校验对应报告，筛查代码也计入系列散列。无论是否开启，脚本都会拦截与原片、造型图、动作参考或其他已选格字节完全相同的文件。重编码、镜像和构图雷同仍须并排看图。

第九张写入后，审核端调用 `verify_complete(order, accepted, job_directory)` 或执行下方命令，重新校验九条记录及文件。此操作不注册为 Agent 工具。只有返回 records_verified 后才能进入整套人工终审。缺图或退回时保留历史版本，在可信存储中重建从变更格开始的审批顺序。更新 packet.py 后，请为既有批次保留旧版代码或重新审核。

```text
python scripts/packet.py local/job local/job/order.json local/job/accepted.json verify
```

## 技术放大与局部融合

审核员单独给出技术放大许可。将原尺寸生成 PNG 的 SHA-256、完整头脸保护矩形和一块非身份纹理矩形写入 review.json。坐标均按原样片左上角起算的整数像素，顺序为 x、y、宽、高。切勿跨订单复用坐标。

```json
{"approved":true,"sha256":"本次通过技术复核的 PNG 散列","face":[480,245,330,382],"tile":[714,1080,360,360]}
```

```text
node scripts/proof.mjs prepare local/job/sample.png local/job/review.json local/job/stage2
node scripts/proof.mjs finish local/job/stage2 local/job/texture.png local/job/stage3
```

1. prepare 接受已摆正的 3∶4 不透明 PNG，宽 720 至 8192（支持原生高于 4K 的底图输入，不再限制 `<= 2880`）。目标尺寸执行**最低 4K 门槛**（默认 `min_short = 2880`，长边至少 `3840`；若输入本身已高于 4K 则原样保留不降采样，可在 `review.json` 中用可选字段 `min_short` 调高门槛但不可低于 2880）。输出底图、待细化块和清单，并如实记录 `nativeWidth/Height`、`resampled`、`native4k` 与 `meets4kMinimum`。不会凭空恢复原生细节。保护矩形由审核员标注并检查，安全间距按比例不低于 48 像素。仅在可信工作目录运行，禁止第三方修改清单。
2. 查看 tile.png，确认没有人脸、身份信息或不宜外传的内容，再用允许的图像工具只编辑这一块，保持视角、压痕、亮度和边界，得到 texture.png。仅支持单块非结构纹理，例如雪面。当前版本不能自动配准偏移，不能用于关节、脸、商标、文字或板刃轮廓。边缘羽化不能替代多块配准。
3. finish 比较候选块宽高比与 16×16 粗略颜色网格。比例偏差达到 1.5%、透明、方向不符、平均通道差大于 10 或峰值大于 45 时回退。阈值是试验参数，尚未按跨模型样本校准。解码错误或文件被替换时中止。通过时只混入有限的亮度高频，边界渐隐，颜色通道最大变化 7。输出后解码，核对保护区、块外和最外圈像素均不变。report.json 留存指标。无论状态都需看整体、局部、边界和原片，报告不等于本人相似度或商业验收。
4. 样片已换脸、换手或装备错误时回到第一阶段。只有局部增益不合格才退到第二阶段底图。批准放大不代表允许生成其余八格。下载前另做授权、标识和交付审核，当前工具仅供内部验证，重编码可能移除原元数据。

## 候选引擎的公平对照

先用同样的原片、造型图、动作图、提示词、参数和图像端，只替换调度，比较实际请求散列和参考顺序。再固定调度只换绘图端，分别记录引擎、版本、种子支持、尺寸、自动扩写、试次、等待、费用和超时。若接口必须改写参数，另列适配组。保留全部首版与返工，盲评随机左右顺序，按人物分开开发集与未见测试集。

建议首轮选 10 位取得授权的成年人，各测 C01 近脸、B04 坐姿与 B09 运动三个难点，每条件两次。每个绘图端 60 张，属于试验设计，尚未运行。先做小样估算费用。报告首版合格率、限定返修后合格率、最差动作、身份投诉、每套实际成本、P50/P95 等待和整套九张通过率。人脸明显不像、肢体或器材结构错误不得靠平均美感分抵消。不可见项另列。没有样本校准前不规定相似度阈值。最终候选还需同一人九格盲审与授权者确认。

## 单板档案与复审

仅用于传统双绑带、已确认领滑脚与板面方向的单板。雪具未知先核实或取得设计授权。双板、快穿件、未知底面或自定义表情沿用自由 `directions`。启用下列可选对象时删除旧方向文案。`lock` 只放主体定位、保留特征与衣饰，不要同时写入两面图案。例子中的颜色和图案只适用于该设计。

```json
{"board_profile":{
  "lead":"左",
  "deck":"亮橙圆头单板，板头一条宽白带，垂直板长轴跨越两侧钢刃",
  "base":"纯亮橙色无图案圆头单板",
  "bindings":"黑色双绑带固定器，每套分别有脚踝带、趾带和镂空高背",
  "goggles":"橙色反光雪镜配黑镜带",
  "rest":"盔上"
}}
```

`lead` 取本人左或右，`rest` 取盔上或覆眼。弱脸只可覆眼。程序为约定机位计算左右和板面。客制镜位或反脚滑行须另行判断。近景不要用外露板头补画幅。首稿直接提交 packet.prompt 与 packet.references，保存实际调用内容。审核端记录每次试次、来源版本、提示词散列与实际参考图顺序，统计首稿最终保留数。

1. 审核者读取当前格的 `review_targets` 及 `review_only`，查看原片与候选图。原有审核字段继续使用。启用档案的每条入选记录还须附 `observations`，键与当前格 targets 完全相同，值为可见事实或遮挡说明。命中关键问题时退回。文字完整性校验无法替代实际读图。
2. 返修只把有问题的键传给 `continuity.repair(packet, ["goggles"])` 等函数，参考顺序固定为问题版、正脸、侧脸、全身。例外情况见下文。不得把审核员批注直接拼入提示词。保存失败稿；重复无改善时回退或转人工。修后重审整图和关联格。不要把修过的中心格称作全自动生成。
3. 竖板正面视角应该看得到固定器内的脚垫，若只剩鞋形侧剪影，可用 `binding_view.binding_view(packet)`。仅在 B12 且订单明确为单条横带、误画成纵条时使用 `binding_view.stripe_view(packet)`。这两条专项返修在四图之后增加一张同订单已审装备图，优先看得到完整双扣和板头标记的提板照。适配器另查至少五图容量，禁止静默省略原片。二次检查底盘宽度、绑带比例和原人物。专项返修不自动触发。
4. 整组对照时，把所有板头方向换算到同一坐标，核对板底、双扣、领滑脚、盔带、衣领、光向、雪粒起点及相邻剪影。对结果负责的审核端在最后一条记录附上 `group_review`。四个文字字段分别写实际复核结论，缺陷未解决时保持退回状态。片单变更后重新审看，禁止自动刷新签名。上下文中的 records 为按审批顺序排列的全部入选记录。

```python
from continuity import review_key

# 仅当九格复审通过后，由审核端记录本次结论
records[-1]["group_review"] = dict(
    key=review_key(records), decision="accepted",
    identity=identity_notes, gear=gear_notes, motion=motion_notes, scene=scene_notes,
)
```

档案九格在 verify 和导出时复核这条记录与当前九张文件散列。单张只需逐项观察。脚本不执行自主视觉审核，不代替 VLM 或人工复核。旧订单继续用原冻结副本。
