"""Trusted server code builds a single request. No network or model credentials."""
import json
import sys
from hashlib import sha256
from pathlib import Path

from plan import LAYOUTS, MOTION_LAYOUTS, TEMPLATES, load_cards, select, single_prompt
from portrait import PROFILES as PORTRAIT_PROFILES
from portrait import validate_portrait
from screen import validate_profiles, validate_screen

SOURCE_ROLES = (
    ("face_front", "正面面部原片，取正脸五官、比例、眼镜与肤质"),
    ("face_side", "侧面面部原片，取侧脸鼻梁与下颌轮廓"),
    ("full_body", "全身与装备原片，取体型、雪服厚度及雪具"),
)
FACE_VISIBILITY_MODES = (
    "clear_front",
    "partial_or_glasses",
    "low_side_profile_only",
    "occluded_or_back",
)
LOW_FACE_VISIBILITY = frozenset({"low_side_profile_only", "occluded_or_back"})
VLM_CHECK_KEYS = frozenset({
    "identity_face",
    "glasses_accessories",
    "body_clothing_volume",
    "pose_gravity_contact",
    "gear_bindings_poles",
    "background_crowd_clean",
    "aesthetic_lighting_4k",
})


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def validate_vlm_audit(record, code, required):
    if not required:
        return
    audit = record.get("vlm_audit")
    if (
        not isinstance(audit, dict)
        or audit.get("version") != 1
        or audit.get("pose") != code
        or audit.get("sha256") != record["sha256"]
        or audit.get("verdict") != "pass"
        or not isinstance(audit.get("reviewer_model"), str)
        or not audit["reviewer_model"].strip()
    ):
        raise ValueError("缺少匹配的 VLM 审核记录或未通过")
    checks = audit.get("checks")
    if (
        not isinstance(checks, dict)
        or set(checks) != VLM_CHECK_KEYS
        or any(v not in ("pass", "unverifiable") for v in checks.values())
    ):
        raise ValueError("VLM 七维审核项缺失或存在未通过项")
    issues = audit.get("issues")
    unverifiable = audit.get("unverifiable")
    if (
        not isinstance(issues, list)
        or len(issues) != 0
        or not isinstance(unverifiable, list)
        or not isinstance(audit.get("human_review_required"), bool)
    ):
        raise ValueError("VLM 审核存在未清零缺陷或字段格式异常")


def build(order, accepted, proposal, root):
    # Never pass a model's output as order or accepted.
    if not isinstance(proposal, dict) or set(proposal) != {"slot"} or type(proposal["slot"]) is not int:
        raise ValueError("Agent 只能提交整数 slot")
    return _prepare(order, accepted, proposal["slot"], root)


def verify_complete(order, accepted, root):
    """Trusted reviewer only. Recheck all records including the final one."""
    return _prepare(order, accepted, None, root)


def _resolve_layout(order, cards):
    gear, mode = order["gear"], order["layout"]
    if mode == "single":
        pose = order.get("pose")
        if not isinstance(pose, str) or not pose.strip():
            raise ValueError("single 模式需要指定单个 pose 编号")
        allow_motion = bool(order.get("motion", True))
        select(cards, gear, [pose], allow_motion)
        return [pose], [1], allow_motion
    if mode == "custom":
        poses = order.get("poses")
        if not isinstance(poses, list) or len(poses) != 9 or not all(isinstance(x, str) for x in poses):
            raise ValueError("custom 模式需要 9 个互异动作编号")
        allow_motion = bool(order.get("motion", False))
        select(cards, gear, poses, allow_motion)
        return list(poses), [5, 1, 2, 3, 4, 6, 7, 8, 9], allow_motion
    ids = LAYOUTS[gear, mode].split()
    return ids, [5, 1, 2, 3, 4, 6, 7, 8, 9], mode in MOTION_LAYOUTS


def _prepare(order, accepted, requested, root):
    gear = order["gear"]
    cards = load_cards()
    ids, sequence, allow_motion = _resolve_layout(order, cards)
    total = len(sequence)

    visibility = order.get("face_visibility")
    if visibility is not None:
        if visibility not in FACE_VISIBILITY_MODES:
            raise ValueError("无效的 face_visibility 边界标记")
        if visibility in LOW_FACE_VISIBILITY and any(code.startswith("C") for code in ids):
            raise ValueError("原片人脸信息不足或被遮挡，禁止生成露脸近景卡，请改选雪镜/环境卡或提示补拍正脸")

    template = order.get("template")
    if template is not None and template not in TEMPLATES:
        raise ValueError(f"未知视觉模板：{template}")

    profiles = order.get("screening", {})
    validate_profiles(profiles, ids)
    portraits = order.get("portrait_checks", {})
    if not isinstance(portraits, dict) or any(
        key not in ids or cards[key].action == "滑行" or value not in PORTRAIT_PROFILES
        for key, value in portraits.items()
    ):
        raise ValueError("面部检查仅用于套餐内双眼及下巴可见的非滑行动作")

    require_vlm = order.get("require_vlm_audit", False)
    if not isinstance(require_vlm, bool):
        raise ValueError("require_vlm_audit 必须为布尔值")

    i = len(accepted)
    if requested is None:
        if i != total:
            raise ValueError(f"整套复核需要 {total} 格记录")
    elif i >= total or requested != sequence[i]:
        raise ValueError("仅允许下一个未验收格，先做中心格" if total == 9 else "仅允许当前唯一未验收格 1")
    if not isinstance(order["blue_sky"], bool) or order["beauty"] not in ("原貌", "轻修", "加强"):
        raise ValueError("请选择有效光线和美颜档")
    if not isinstance(order["lock"], str) or not order["lock"].strip():
        raise ValueError("缺少授权造型及保持项")
    root = Path(root).resolve(strict=True)

    def ref(role, relative):
        path = (root / relative).resolve(strict=True)
        if not path.is_relative_to(root) or not path.is_file() or path.suffix.lower() not in (".png", ".jpeg", ".jpg", ".webp"):
            raise ValueError("参考图必须在当前订单目录内")
        return {"role": role, "file": path.relative_to(root).as_posix(), "sha256": digest(path)}

    refs = []
    primary_face_sha = None
    sources = order.get("sources")
    if sources is not None:
        if not isinstance(sources, dict) or not sources:
            raise ValueError("sources 必须为非空对象，支持 face_front / face_side / full_body")
        valid_keys = {k for k, _ in SOURCE_ROLES}
        if set(sources) - valid_keys or any(not isinstance(v, str) or not v.strip() for v in sources.values()):
            raise ValueError("sources 仅支持 face_front / face_side / full_body 相对路径")
        for key, role_text in SOURCE_ROLES:
            if key in sources:
                item = ref(role_text, sources[key])
                refs.append(item)
                if key == "face_front":
                    primary_face_sha = item["sha256"]
    if order.get("source"):
        single_src = ref("身份原片", order["source"])
        if not any(r["file"] == single_src["file"] for r in refs):
            refs.insert(0, single_src)
        if primary_face_sha is None:
            primary_face_sha = single_src["sha256"]
    if not refs:
        raise ValueError("缺少身份原片 source 或 sources")
    if primary_face_sha is None:
        primary_face_sha = refs[0]["sha256"]

    if order.get("outfit"):
        refs.append(ref("仅取装备与造型", order["outfit"]))
    poses = {key: ref("仅取人物姿势、握点和画面左右，忽略脸、表情、造型及光线", val)
             for key, val in order.get("pose_refs", {}).items()}
    if set(poses) - set(ids):
        raise ValueError("动作参考与套餐不匹配")
    config = {"version": 1, "order": order, "refs": list(refs), "poses": ids, "pose_refs": poses,
              "catalog": digest(Path(__file__).parents[1] / "references/poses.md"),
              "planner": digest(Path(__file__).with_name("plan.py")),
              "builder": digest(__file__)}
    if profiles:
        config["screen"] = digest(Path(__file__).with_name("screen.py"))
    if portraits:
        config["portrait"] = digest(Path(__file__).with_name("portrait.py"))
    series = sha256(json.dumps(config, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    seen = {item["sha256"] for item in [*refs, *poses.values()]}
    for n, record in enumerate(accepted):
        approved = ref("已审中心格，仅取光向、色调和装备，不取表情与动作", record["file"])
        if (record["slot"] != sequence[n] or record["series"] != series
                or record["sha256"] != approved["sha256"] or record.get("review") != "accepted"
                or record.get("person_ok") is not True or record.get("gear_ok") is not True
                or record.get("pose_ok") is not True):
            raise ValueError("前一格未审核或系列/图像已改变")
        if approved["sha256"] in seen:
            raise ValueError("入选图与参考图或其他格完全重复")
        seen.add(approved["sha256"])
        code = ids[sequence[n] - 1]
        validate_screen(record, code, profiles.get(code))
        validate_portrait(record, portraits.get(code), primary_face_sha)
        validate_vlm_audit(record, code, require_vlm)
        if n == 0 and total == 9:
            refs.append(approved)
    if requested is None:
        return {"status": "records_verified", "series": series, "slots": sequence}
    slot = sequence[i]
    card = select(cards, gear, [ids[slot - 1]], allow_motion)[0]
    if card.code in poses:
        refs.append(poses[card.code])
    show = order["beauty"]
    treatment = {"原貌": "仅还原曝光，不改变肤质。",
                 "轻修": "淡化暂时痘印，保留细纹、肤色和特征痣。",
                 "加强": "局部均衡肤色与阴影、淡化临时斑点，保留毛孔和年龄。"}[show]
    lock = "。".join(f"图{n}{r['role']}" for n, r in enumerate(refs, 1))
    lock += "。本组保持项为" + order["lock"] + "。" + treatment + "不瘦脸、不放大眼睛。"
    if card.code in order.get("directions", {}):
        lock += order["directions"][card.code]
    prompt = single_prompt([card], gear, lock, order["blue_sky"], template=template)
    return {"series": series, "slot": slot, "pose": card.code, "template": template,
            "references": refs,
            "prompt": prompt, "prompt_sha256": sha256(prompt.encode()).hexdigest(),
            "review_only": card.reject, "screen_profile": profiles.get(card.code),
            "portrait_profile": portraits.get(card.code),
            "require_vlm_audit": require_vlm,
            "min_delivery_resolution": [2880, 3840],
            "status": "needs_render_and_review"}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 5:
        sys.exit("packet.py ROOT ORDER.json ACCEPTED.json SLOT|verify")
    def read(p):
        return json.loads(Path(p).read_text(encoding="utf-8-sig"))
    try:
        order, accepted = read(sys.argv[2]), read(sys.argv[3])
        if sys.argv[4] == "verify":
            result = verify_complete(order, accepted, sys.argv[1])
        else:
            result = build(order, accepted, {"slot": int(sys.argv[4])}, sys.argv[1])
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, TypeError, KeyError) as e:
        sys.exit(f"blocked: {e}")
