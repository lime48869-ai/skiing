"""Offline portrait proportions. No identity score or automated acceptance."""

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path
from statistics import median

MODEL_SHA256 = "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"
PROFILES = ("visible", "dark-collar")
ADVICE = {
    "height": "对照相近角度的原片，分别看眼角线至鼻底、鼻底至唇缝、唇缝至下巴。先核对俯仰和镜头距离，保持颧宽、眼距与下颌轮廓，禁止按百分比拉整张脸。",
    "midface": "对照原片检查鼻底相对眼线与唇缝的位置，保持眼距、鼻翼、下颌宽度和自然表情。避免为迁就雪镜而挤压中面部。",
    "collar": "维持头部高度、脸型、下颌投影和肩线，仅收拢深色保暖内领与围脖，覆盖颈根，保留衣料褶皱和下巴下方的自然暗部。",
}


def detector(path):
    from mediapipe.tasks.python import BaseOptions, vision

    buf = Path(path).read_bytes()
    if sha256(buf).hexdigest() != MODEL_SHA256:
        raise ValueError("人脸关键点模型版本不符")
    return vision.FaceLandmarker.create_from_options(
        vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=buf),
            num_faces=2,
            output_facial_transformation_matrixes=True,
        )
    )


def geometry(points, rotation):
    """Project onto the normal to the outer canthus line, in pixel coordinates."""
    import cv2
    import numpy as np

    left, right = points[33], points[263]
    mid = (left + right) / 2
    d = float(np.linalg.norm(right - left))
    if d < 1:
        raise ValueError("眼角定位不稳定")
    u = (right - left) / d
    v = np.array([-u[1], u[0]])
    width = float((points[454] - points[234]) @ u)
    nose, upper, lower, chin = [float((points[k] - mid) @ v) for k in (2, 13, 14, 152)]
    mouth = (upper + lower) / 2
    if not (width > d and 0 < nose < mouth < chin):
        raise ValueError("轮廓或垂直顺序异常")
    pitch, yaw, _ = cv2.RQDecomp3x3(rotation[:3, :3])[0]
    return {
        "eye_center": mid.round(2).tolist(),
        "axis": v.round(5).tolist(),
        "chin": points[152].round(2).tolist(),
        "width": round(width, 2),
        "pitch": round(pitch, 2),
        "yaw": round(yaw, 2),
        "gap": round(abs(lower - upper) / width, 4),
        "eye_chin": round(chin / width, 4),
        "eye_chin_by_eyes": round(chin / d, 4),
        "eye_nose": round(nose / width, 4),
        "nose_lip": round((mouth - nose) / width, 4),
        "lip_chin": round((chin - mouth) / width, 4),
        "nose_share": round(nose / chin, 4),
    }


def locate(img, model, box=None):
    import cv2
    import mediapipe as mp
    import numpy as np

    h, w = img.shape[:2]
    x, y, right, bottom = box or (0, 0, w, h)
    sub = img[y:bottom, x:right]
    rgb = cv2.cvtColor(sub, cv2.COLOR_BGR2RGB)
    result = model.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
    if len(result.face_landmarks) != 1:
        raise ValueError("未检测到唯一清晰的脸")
    pts = np.array(
        [[p.x * (right - x) + x, p.y * (bottom - y) + y] for p in result.face_landmarks[0]]
    )
    if any(
        not (x < pts[k, 0] < right and y < pts[k, 1] < bottom)
        for k in (33, 263, 234, 454, 152, 2, 13, 14)
    ):
        raise ValueError("关键位置出画")
    return geometry(pts, result.facial_transformation_matrixes[0])


def measure(img, model):
    h, w = img.shape[:2]
    full = locate(img, model)
    if full["width"] < 120:
        raise ValueError("脸宽不足 120 像素")
    x, y = full["eye_center"]
    span = full["width"]
    # Remeasure on a tighter window. No pixel edits or saved crops.
    box = (
        max(0, int(x - span)),
        max(0, int(y - 0.8 * span)),
        min(w, int(x + span)),
        min(h, int(y + 1.2 * span)),
    )
    detail = locate(img, model, box)
    if (
        abs(detail["width"] / span - 1) > 0.12
        or max(abs(a - b) for a, b in zip(detail["eye_center"], [x, y])) > 0.08 * span
    ):
        raise ValueError("两次定位不一致")
    return [full, detail]


def dark_edge(img, g):
    """Under-chin dark neutral boundary on five parallel rays, only for known dark collars."""
    import numpy as np

    span = g["width"]
    down = np.array(g["axis"])
    across = np.array([down[1], -down[0]])
    hits = []
    for lateral in (-0.12, -0.06, 0, 0.06, 0.12):
        origin = np.array(g["chin"]) + lateral * span * across
        pix = np.rint(origin + np.arange(round(span * 0.60))[:, None] * down).astype(int)
        if (
            (pix < 0).any()
            or (pix[:, 0] >= img.shape[1]).any()
            or (pix[:, 1] >= img.shape[0]).any()
        ):
            continue
        row = img[pix[:, 1], pix[:, 0]].astype(float)
        high, low = row.max(axis=1), row.min(axis=1)
        dark = (high < 85) & ((high - low) < 24)
        n = max(3, round(0.04 * span))
        starts = np.where(np.convolve(dark.astype(float), np.ones(n), mode="valid") >= 0.9 * n)[0]
        if len(starts):
            hits.append(float(starts[0]) / span)
    if len(hits) < 4 or max(hits) - min(hits) > 0.13:
        return None
    return round(median(hits), 3)


def compare(ref, sample, flags, uncertain, evidence):
    for a, b in zip(ref, sample):
        if (
            max(abs(a["yaw"]), abs(b["yaw"])) > 12
            or abs(a["yaw"] - b["yaw"]) > 8
            or abs(a["pitch"] - b["pitch"]) > 8
            or max(abs(a["pitch"]), abs(b["pitch"])) > 22
        ):
            uncertain.append("侧转或俯仰角不适合正面比较")
            return
        if max(a["gap"], b["gap"]) > 0.055 or abs(a["gap"] - b["gap"]) > 0.025:
            uncertain.append("张口或表情差异影响下巴位置")
            return
    for key in ("eye_chin", "eye_chin_by_eyes", "nose_share"):
        delta = [round(y[key] / x[key] - 1, 4) for x, y in zip(ref, sample)]
        evidence[key + "_delta"] = delta
    height = evidence["eye_chin_delta"]
    eyes = evidence["eye_chin_by_eyes_delta"]
    share = evidence["nose_share_delta"]

    def consistent(values, limit):
        return max(values) <= -limit or min(values) >= limit

    if consistent(height + eyes, 0.05):
        flags.append("height")
    elif max(map(abs, height + eyes)) >= 0.05 or any(
        abs(x - y) > 0.06 for x, y in zip(height, eyes)
    ):
        uncertain.append("脸宽与眼角间距两种基准或两次取景结论不一致，人工对齐检查")
    if consistent(share, 0.06):
        flags.append("midface")
    elif max(map(abs, share)) >= 0.06:
        uncertain.append("两次取景的鼻底相对位置变化不稳定")


def inspect(reference, candidate, profile, model):
    import cv2
    import numpy as np

    if profile not in PROFILES:
        raise ValueError("请选择适用的可见面部配置")
    evidence, unknown, digests = {}, [], {}
    flags = []
    for label, path, role in (("reference", reference, "原片"), ("candidate", candidate, "样片")):
        data = Path(path).read_bytes()
        digests[label] = sha256(data).hexdigest()
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("图片解码失败")
        try:
            evidence[label] = measure(img, model)
        except ValueError as err:
            unknown.append(role + str(err))
            continue
        if label == "candidate" and profile == "dark-collar":
            g = evidence[label][0]
            edge = dark_edge(img, g) if abs(g["yaw"]) <= 12 and abs(g["pitch"]) <= 22 else None
            evidence["collar_gap"] = edge
            if edge is None:
                unknown.append("深色领口边界不清或角度不适用")
            elif edge > 0.28:
                flags.append("collar")
    if "reference" in evidence and "candidate" in evidence:
        compare(evidence["reference"], evidence["candidate"], flags, unknown, evidence)
    return {
        "version": 1,
        "profile": profile,
        "source_sha256": digests["reference"],
        "sha256": digests["candidate"],
        "flags": flags,
        "uncertain": unknown,
        "status": "flag" if flags else "uncertain" if unknown else "check",
        "evidence": evidence,
        "repair_suggestions": [ADVICE[f] for f in flags],
        "human_review_required": True,
    }


def validate_portrait(record, profile, source):
    if profile is None:
        return
    report = record.get("portrait")
    if (
        not isinstance(report, dict)
        or report.get("version") != 1
        or report.get("source_sha256") != source
        or report.get("sha256") != record["sha256"]
        or report.get("profile") != profile
        or report.get("human_review_required") is not True
    ):
        raise ValueError("面部检查与原片、样片或配置不匹配")
    flags, unknown, evidence = report.get("flags"), report.get("uncertain"), report.get("evidence")
    if (
        not isinstance(flags, list)
        or not isinstance(unknown, list)
        or not isinstance(evidence, dict)
        or report.get("status") != ("flag" if flags else "uncertain" if unknown else "check")
        or (
            not unknown
            and any(
                k not in evidence
                for k in ("reference", "candidate", "eye_chin_delta", "nose_share_delta")
            )
        )
        or (not unknown and profile == "dark-collar" and evidence.get("collar_gap") is None)
    ):
        raise ValueError("面部报告缺失或状态异常")
    reason = record.get("portrait_resolution")
    if (flags or unknown) and (not isinstance(reason, str) or not reason.strip()):
        raise ValueError("面部疑点未单独复核")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cli = argparse.ArgumentParser(
        description="正脸比例与深色领口试验。仅用于人工已看清双眼、鼻底、唇、下巴的单人照片。"
    )
    cli.add_argument("reference")
    cli.add_argument("candidate")
    cli.add_argument("--model", required=True)
    cli.add_argument("--profile", choices=PROFILES, required=True)
    args = cli.parse_args()
    with detector(args.model) as model:
        print(
            json.dumps(
                inspect(args.reference, args.candidate, args.profile, model),
                ensure_ascii=False,
                indent=2,
            )
        )
