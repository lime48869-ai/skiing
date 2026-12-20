"""Optional offline screening of specific skiing templates; never authorizes delivery."""

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path

MODEL_SHA256 = "5134a3aad27a58b93da0088d431f366da362b44e3ccfbe3462b3827a839011b1"
PROFILES = {
    "B02": ("walk",),
    "S02": ("walk",),
    "B04": ("seat", "seat-gold-left"),
    "B09": ("pink-edge",),
}
CASE_SPECIFIC_PROFILES = frozenset({"seat-gold-left", "pink-edge"})
REPAIRS = {
    "lead": "保持原片人物、场景和负重装备。画面右手稳板，右脚向前踩实，左后跟抬起，左侧空手自然前摆。复查肩胯、膝盖和鞋底，不改成站姿。",
    "support": "保留人物身份和装备。坐姿改为画面右下方的手压入髋后雪面，画面左前臂搭膝。按本人侧别重新核对饰物，禁止整图镜像。",
    "watch": "只修两处袖口。画面左侧搭膝手无表，唯一的金色腕表在画面右侧撑雪手上。保留手指、脸、动作、服装和光线。",
    "gap": "保持人、动作、雪板弧度和飞雪。调整坡面，沿两靴下方的受力刃补连续浅槽和贴刃阴影，只有圆弧板头可离雪。",
}


def validate_profiles(profiles, ids):
    if not isinstance(profiles, dict) or any(
        code not in ids or name not in PROFILES.get(code, ()) for code, name in profiles.items()
    ):
        raise ValueError("筛查类型与动作不兼容")


def validate_screen(record, code, profile):
    """The trusted reviewer attaches an unchanged report. Never trust agent assertions."""
    if not profile:
        return
    report = record.get("screen")
    if (
        not isinstance(report, dict)
        or report.get("sha256") != record["sha256"]
        or report.get("pose") != code
        or report.get("profile") != profile
        or report.get("version") != 1
    ):
        raise ValueError("缺少对应动作、图片及配置的筛查报告")
    flags, unknown = report.get("flags"), report.get("uncertain")
    if (
        not isinstance(flags, list)
        or not isinstance(unknown, list)
        or report.get("human_review_required") is not True
        or not isinstance(report.get("evidence"), dict)
        or report.get("status") != ("flag" if flags else "uncertain" if unknown else "check")
    ):
        raise ValueError("筛查状态无效")
    if flags or unknown:
        reason = record.get("manual_resolution")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("疑点尚未由审核员复核，不可继续")


def walk(points, evidence, flags, unknown):
    # Template is front-facing, gear carried at screen right. No inference about actual handedness.
    def pair(i):
        return sorted(points[i : i + 2], key=lambda p: p.x)

    ankles, toes, knees = pair(27), pair(31), pair(25)
    hands = pair(15)
    if min(p.visibility for p in ankles + toes + knees + hands) < 0.55 or any(
        not (0 < p.x < 1 and 0 < p.y < 1) for p in ankles + toes + knees + hands
    ):
        unknown.append("靴子、膝盖或手腕不可见")
        return
    if min(b.x - a.x for a, b in (ankles, toes, knees)) < 0.035 or any(
        (points[i].x - points[i + 1].x) * (points[27].x - points[28].x) <= 0
        for i in (11, 15, 25, 31)
    ):
        unknown.append("肢体交叉或遮挡，无法区分左右")
        return
    # Lower in frame and closer to camera must agree. z is estimated, not measured.
    dy = ankles[1].y - ankles[0].y
    dz = ankles[0].z - ankles[1].z
    toe = toes[1].y - toes[0].y
    swing = points[23 if hands[0] is points[15] else 24].z - hands[0].z
    evidence.update(
        ankle_y=round(dy, 3),
        ankle_depth=round(dz, 3),
        toe_y=round(toe, 3),
        free_wrist_depth=round(swing, 3),
    )
    if min(abs(dy), abs(toe)) < 0.017 or abs(dz) < 0.06 or dy * dz <= 0 or dy * toe <= 0:
        unknown.append("足尖、踝高差与估算前后关系不明确")
        return
    evidence["leading_foot"] = "右" if dy > 0 else "左"
    if dy < 0:
        flags.append("lead")
    if swing < 0.08:
        unknown.append("空手前摆幅度不清，请对照肩胯与后跟")
    elif dy < 0:
        evidence["gait"] = "左脚在前，左腕也偏前，疑似顺拐"


def watch_score(hsv, wrist):
    """Experimental cue for a gold band + pale dial against a black glove only."""
    import cv2
    import numpy as np

    h, w = hsv.shape[:2]
    x, y = int(wrist.x * w), int(wrist.y * h)
    radius = round(0.11 * w)
    x0, y0 = max(x - radius, 0), max(y - radius, 0)
    patch = hsv[y0 : y + radius, x0 : x + radius]
    hue, s, v = cv2.split(patch)

    def avg(mask, width):
        k = max(3, round(width * w))
        return cv2.boxFilter(mask.astype("float32"), -1, (k, k), borderType=cv2.BORDER_CONSTANT)

    score = (
        avg((hue >= 8) & (hue <= 27) & (v >= 85) & (s >= 55) & (s <= 240), 0.033)
        * avg((s < 60) & (v > 85), 0.014)
        * avg(v < 85, 0.06)
    )
    row, col = np.unravel_index(score.argmax(), score.shape)
    return round(float(score[row, col]), 4), [int(col + x0), int(row + y0)]


def seated(points, hsv, profile, evidence, flags, unknown):
    left, right = sorted(points[15:17], key=lambda p: p.x)
    support = max((left, right), key=lambda p: p.y)
    if (
        not all(0 < p.x < 1 and 0 < p.y < 1 for p in (left, right))
        or support.visibility < 0.30
        or right.x - left.x < 0.20
        or abs(left.y - right.y) < 0.11
        or abs(support.y - max(points[23].y, points[24].y)) > 0.13
    ):
        unknown.append("手腕或支撑关系不清")
        return
    evidence["support_side"] = "左" if support is left else "右"
    evidence["wrist_visibility"] = [round(p.visibility, 2) for p in (left, right)]
    if support is left:
        flags.append("support")
        return  # Resolve pose before giving any screen-relative wrist directions.
    if profile == "seat-gold-left":
        a, pa = watch_score(hsv, left)
        b, pb = watch_score(hsv, right)
        evidence.update(gold_cue=[a, b], gold_locations=[pa, pb])
        if max(a, b) < 0.08 or abs(a - b) < 0.045:
            unknown.append("金色表带、浅色表盘和深色手套的组合不够清楚")
        elif a > b:
            flags.append("watch")


def board_gap(hsv, evidence, flags, unknown):
    import numpy as np

    h, w = hsv.shape[:2]
    hue, s, v = (hsv[:, :, k] for k in range(3))
    pink = (hue > 145) & (hue < 178) & (s > 125) & (v > 80)
    sky = (hue >= 98) & (hue <= 119) & (v > 100) & (s > 100)
    blue = sky & (v > 190)
    pink[: h // 2, :] = False
    cols = np.flatnonzero(pink.sum(axis=0) > 0.025 * h)
    if len(cols) < 0.52 * w or sky[: h // 4].mean() < 0.18:
        unknown.append("无法定位连续粉色板底或蓝天")
        return
    span = cols[-1] - cols[0]
    cols = cols[(cols > cols[0] + 0.2 * span) & (cols < cols[-1] - 0.2 * span)]
    edge = h - 1 - np.argmax(pink[:, cols][::-1], axis=0)
    if len(cols) < 0.30 * w or edge.max() > 0.96 * h:
        unknown.append("板底遮挡或紧贴裁切边")
        return
    # A broad uninterrupted stripe is needed. Deck graphics and bindings break it up.
    fill = pink[:, cols].sum(axis=0) / (edge - np.argmax(pink[:, cols], axis=0) + 1)
    if np.median(fill) < 0.90 or len(cols) < 0.50 * span:
        unknown.append("颜色中断，可能是板面或固定器遮挡")
        return
    offsets = np.arange(round(0.006 * h), round(0.025 * h))
    gap = blue[edge[:, None] + offsets, cols[:, None]].mean(axis=1) > 0.5
    run = longest = 0
    for i, hit in enumerate(gap):
        run = (run + 1 if i and cols[i] == cols[i - 1] + 1 else 1) if hit else 0
        longest = max(longest, run)
    evidence["blue_run_fraction"] = round(float(longest / span), 3)
    if longest > 0.09 * span:
        flags.append("gap")
    elif longest > 0.025 * span:
        unknown.append("板下局部蓝色可能是雪影，请检查受力刃")


def landmarker(path):
    from mediapipe.tasks.python import BaseOptions, vision

    buf = Path(path).read_bytes()
    if sha256(buf).hexdigest() != MODEL_SHA256:
        raise ValueError("姿态模型文件版本不一致")
    return vision.PoseLandmarker.create_from_options(
        vision.PoseLandmarkerOptions(base_options=BaseOptions(model_asset_buffer=buf), num_poses=2)
    )


def inspect_image(path, pose, profile, detector=None):
    import cv2
    import numpy as np

    validate_profiles({pose: profile}, [pose])
    data = Path(path).read_bytes()
    img = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("无法解码图片")
    h, w = img.shape[:2]
    flags, unknown, evidence = [], [], {}
    if w < 720 or abs(w / h - 0.75) > 0.01:
        unknown.append("仅在短边至少 720 的 3∶4 竖幅模板上试验")
    elif profile == "pink-edge":
        board_gap(cv2.cvtColor(img, cv2.COLOR_BGR2HSV), evidence, flags, unknown)
    else:
        import mediapipe as mp

        image = mp.Image(
            image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        )
        poses = detector.detect(image).pose_landmarks
        if len(poses) != 1:
            unknown.append("未定位唯一主体")
        elif profile == "walk":
            walk(poses[0], evidence, flags, unknown)
        else:
            seated(
                poses[0], cv2.cvtColor(img, cv2.COLOR_BGR2HSV), profile, evidence, flags, unknown
            )
    report = {
        "version": 1,
        "pose": pose,
        "profile": profile,
        "scope": "case-specific" if profile in CASE_SPECIFIC_PROFILES else "general",
        "sha256": sha256(data).hexdigest(),
        "size": [w, h],
        "evidence": evidence,
        "flags": flags,
        "uncertain": unknown,
        "status": "flag" if flags else "uncertain" if unknown else "check",
        "repair_suggestions": [REPAIRS[f] for f in flags],
        "human_review_required": True,
    }
    if profile in CASE_SPECIFIC_PROFILES:
        report["scope_note"] = "仅限历史特定配色/饰物样片（左腕金表或饱和纯粉板底），禁止套用于普通陌生游客订单；通用质检请使用 references/audit.md 的 VLM 七维审片。"
    return report


def main():
    from contextlib import nullcontext

    parser = argparse.ArgumentParser(description="本地专项筛查，全部结果仍须人审")
    parser.add_argument("pose", choices=PROFILES)
    parser.add_argument("profile")
    parser.add_argument("image", type=Path)
    parser.add_argument("--model", type=Path)
    args = parser.parse_args()
    validate_profiles({args.pose: args.profile}, [args.pose])
    if args.profile != "pink-edge" and not args.model:
        parser.error("姿态筛查需要 --model")
    with nullcontext() if args.profile == "pink-edge" else landmarker(args.model) as detector:
        result = inspect_image(args.image, args.pose, args.profile, detector)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
