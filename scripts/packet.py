"""Trusted server code builds a single request. No network or model credentials."""
from hashlib import sha256
from pathlib import Path
import json
import sys

from plan import LAYOUTS, load_cards, select, single_prompt


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def build(order, accepted, proposal, root):
    # Never pass a model's output as order or accepted.
    if not isinstance(proposal, dict) or set(proposal) != {"slot"} or type(proposal["slot"]) is not int:
        raise ValueError("Agent 只能提交整数 slot")
    gear, mode = order["gear"], order["layout"]
    ids = LAYOUTS[gear, mode].split()
    sequence = [5, 1, 2, 3, 4, 6, 7, 8, 9]
    i = len(accepted)
    if i >= 9 or proposal["slot"] != sequence[i]:
        raise ValueError("仅允许下一个未验收格，先做中心格")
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

    refs = [ref("身份原片", order["source"])]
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
    series = sha256(json.dumps(config, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    for n, record in enumerate(accepted):
        approved = ref("已审中心格，仅取光向、色调和装备，不取表情与动作", record["file"])
        if (record["slot"] != sequence[n] or record["series"] != series
                or record["sha256"] != approved["sha256"] or record.get("review") != "accepted"
                or record.get("person_ok") is not True or record.get("gear_ok") is not True
                or record.get("pose_ok") is not True):
            raise ValueError("前一格未审核或系列/图像已改变")
        if n == 0:
            refs.append(approved)
    slot = sequence[i]
    card = select(load_cards(), gear, [ids[slot-1]], mode == "motion")[0]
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
    prompt = single_prompt([card], gear, lock, order["blue_sky"])
    return {"series": series, "slot": slot, "pose": card.code, "references": refs,
            "prompt": prompt, "prompt_sha256": sha256(prompt.encode()).hexdigest(),
            "review_only": card.reject, "status": "needs_render_and_review"}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 5:
        sys.exit("packet.py ROOT ORDER.json ACCEPTED.json SLOT")
    def read(p):
        return json.loads(Path(p).read_text(encoding="utf-8-sig"))
    try:
        result = build(read(sys.argv[2]), read(sys.argv[3]), {"slot": int(sys.argv[4])}, sys.argv[1])
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, TypeError, KeyError) as e:
        sys.exit(f"blocked: {e}")
