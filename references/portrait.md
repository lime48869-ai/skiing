# 面部与领口复核

用于单人、近正面、双眼外眼角到下巴清楚可见、表情相近的照片。先看图。雪镜遮眼、领口挡下巴、多人、广角明显、笑容差异大或仅有侧脸时，保留可见信息，交人工逐项对照。模型可能在遮挡物下面猜出关键点，检测到脸并不能证明眼睛可见。禁止据此给出身份分、真实身体尺寸或修脸百分比。

## 本地执行

复用 [专项筛查环境](screening.md) 的 Python 依赖。使用 [MediaPipe Face Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker?tab=Python) 的静态关键点和姿态矩阵。首次下载权重后离线运行。脚本检查文件 SHA-256，模型和个案输出保存在本地。

```powershell
$python = "local/screen-env/Scripts/python.exe"
Invoke-WebRequest -Uri "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task" -OutFile local/face.task
& $python scripts/portrait.py local/job/source.jpg local/job/sample.png --profile visible --model local/face.task
```

选择 visible 检查面部，只有样片穿深色低饱和内领并且希望检查保暖时才选 dark-collar。确认使用已摆正、未经非等比缩放的可信文件。参考图和样片顺序固定。单张 CLI 不发起生成。

## 读报告

1. 整图定位后在较紧的取景窗口独立重测。沿两侧外眼角连线的法向测量投影，消除平面旋转。原片和样片各保留两组。脸宽小于 120 像素、定位不稳、角度或张口差异大时提示人工核对。基于脸部矩阵的角度只是估计值，不用于衡量颈椎姿态。
2. eye_chin 和 eye_chin_by_eyes 分别以估计脸宽、外眼角间距为分母。两种基准在两次测量中同向偏移至少 5% 才提示 height。基准不一致时保留疑点。nose_share 为眼角线到鼻底占眼角线到下巴的比例，两次相对原片同向偏移至少 6% 才提示 midface。结合 eye_nose、nose_lip、lip_chin 判断哪段值得看。偏移提示不等于应该反向拉伸。
3. collar_gap 是从估计下巴向下沿五条平行线搜索连续深色中性区域的距离中位数，除以脸宽。超过 0.28 提示 collar。胡须、阴影、深肤色、彩色衣领和围脖褶皱都会干扰。它只测可见画面间隙。判断头前伸还要看耳后到肩、下颌到锁骨、胸腔朝向及镜头距离，正面证据不足时记不可验。
4. 这些阈值用于开发样例分流。check、flag、uncertain 都需要人看。真实问题退回，参考 [返修说明](prompting.md)。不得只凭通过阈值接受样片。
5. **第九轮实测限制**：全身远景佩戴深色头盔（脸宽常不足 120 像素），或三分之二侧身回眸同时佩戴头盔与近视眼镜时，即便在 4K 尺度下 MediaPipe 整图仍可能漏检并返回 `uncertain`；此时应保留 `uncertain` 并转入 [VLM 结构化审片](audit.md) 与人工并排对照，切勿将漏检误判为脸部异常，也不可因此跳过人工复核。

## 局部回贴条件

用户要求分区合成时，先保留构图完整的底图与已核验的同动作局部候选。只在衣领、帽沿、肩线附近有共同纹理，且视角、身份、光向、头部朝向一致时对齐。整张脸在同一块内，避免沿眼、唇、下巴或手指拼接。边界尽量放在帽沿和内领布料内，逐张定位，不复用他人坐标。若出现重影、脸形漂移、背景或手套错位，回退并保留问题版。检查外部像素及边界，合成后重跑复核。此流程单独处理经授权的人像修订，不能绕过 proof.mjs 技术放大时的头脸保护。仓库不含通用人脸拼合程序。

## 订单接入

可信订单可按格位对应动作配置 portrait_checks。仅对清晰可见的非滑行动作启用。服务端用订单身份原片及入选文件调用脚本，将完整报告附在审核记录的 portrait 字段。出现 flag 或 uncertain 时另写 portrait_resolution，说明人工观察到什么及为何可接受。只有实际核验通过才能设置 person_ok。换图重新跑，报告必须对应两张文件的散列及配置。敏感测量数据与原片均不发送给调度模型。该机制假定审核记录来自可信服务，不验证审核人身份。
