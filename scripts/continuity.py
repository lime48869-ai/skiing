"""Shot-specific evidence and repair text for conventional strap snowboards."""
from hashlib import sha256
import json

from plan import camera_for, snow_for
from series import directions

FIELDS = {"lead", "deck", "base", "bindings", "goggles", "rest"}
BASE = {"B07", "B09", "B10", "B11"}
UPRIGHT = {"B01", "B03", "B05", "B13"}


def validate_board(order, ids, obscured):
    if "board_profile" not in order:
        return
    b = order["board_profile"]
    if (order["gear"] != "board" or not isinstance(b, dict) or set(b) != FIELDS
            or any(not isinstance(v, str) or not v.strip() for v in b.values())
            or b["lead"] not in ("左", "右") or b["rest"] not in ("覆眼", "盔上")):
        raise ValueError("单板档案需要领滑脚、板面、板底、绑带固定器、雪镜和停稳镜位")
    if obscured and b["rest"] != "覆眼":
        raise ValueError("正脸不可验时雪镜保持覆眼")
    if set(ids) & set(order.get("directions", {})):
        raise ValueError("单板档案自动计算方向，勿叠加旧 directions")


def constraints(c, b):
    """One visible board surface per prescribed view. No hidden graphics in the prompt."""
    foot = b["lead"]
    moving = c.action == "滑行"
    lens = ("镜片完全覆盖双眼，镜带绕盔，鼻托贴鼻梁" if moving or b["rest"] == "覆眼"
            else "唯一一副镜片移到盔上，露出眉眼")
    checks = {"goggles": b["goggles"] + "，" + lens + "。"}
    if c.code.startswith("C"):
        return checks
    if c.code in BASE:
        checks["surface"] = "镜头只看见滑行底面，板底从头到尾为" + b["base"] + "。"
    else:
        checks["surface"] = "固定器所在的板面可见处为" + b["deck"] + "。"
    if c.code != "B07":
        orientation = ""
        if c.code in UPRIGHT:
            opposite = "右" if foot == "左" else "左"
            orientation = f"板头向上，两只高背同在画面{foot}边，趾带朝{opposite}。"
        elif c.code in ("B02", "B12", "B06"):
            nose = "右" if foot == "左" else "左"
            orientation = f"板头在画面{nose}，两高背均在板的上沿，趾带在下沿。"
        state = "双靴分别入扣。" if moving or c.code in ("B04", "B08") else "两扣空置，靴上没有板扣。"
        checks["bindings"] = "仅两套" + b["bindings"] + "，间距约肩宽。" + orientation + state
    if moving:
        checks["lead"] = directions(foot)[c.code]
    return checks


def shot_rules(c, b):
    checks = constraints(c, b)
    if c.code in ("B02", "B03", "C01", "C02", "B05", "B06"):
        detail = directions(b["lead"])[c.code]
        if c.code == "C01" and b["rest"] == "覆眼":
            detail = "略仰头，自然露齿笑，镜片保持覆眼。"
        checks["gesture"] = detail
    elif c.code == "B13":
        checks["gesture"] = "目光跟随踢起的雪，嘴角上扬。"
    elif c.code == "B12":
        checks["gesture"] = "单手压出雪窝，另一手松搭高膝，自然看向镜头。"
    return checks


def review_targets(c, checks, template):
    targets = dict(checks, framing=camera_for(c, template, None), pose=c.pose)
    targets["portrait"] = "按同角度原片保留脸宽、眼鼻唇下颌间距与肤质。头随肩转，内领贴颈，保留既有遮挡。"
    targets["snow"] = snow_for(c) or c.camera
    return targets


def repair(packet, issues):
    """Use the rejected frame first, then the three original identity views."""
    targets = packet["review_targets"]
    if (not isinstance(issues, list) or not issues
            or any(not isinstance(k, str) or k not in targets for k in issues)
            or len(set(issues)) != len(issues)):
        raise ValueError("返修项必须来自当前格的审核清单且不重复")
    return ("只编辑图1这张3∶4竖幅实拍。图2至4分别是同一主体正脸、侧脸、体型参考。"
            "仅修改以下问题，其余人物特征、造型、光影和未涉及的动作、构图均保持图1。"
            + "".join(targets[k] for k in issues))


def review_key(records):
    return sha256(json.dumps([(r["slot"], r["sha256"]) for r in records]).encode()).hexdigest()


def validate_group(records):
    check = records[-1].get("group_review")
    if (not isinstance(check, dict) or check.get("key") != review_key(records)
            or not all(isinstance(check.get(k), str) and check[k].strip()
                       for k in ("identity", "gear", "motion", "scene"))
            or check.get("decision") != "accepted"):
        raise ValueError("需对当前九图复核人物、装备、动作和场景")
