"""Draft directions for the board series before opening an order. No image calls."""
import argparse
import json
import sys


def directions(lead):
    """Screen projection assumes a toe-side camera on B09/B10, heel-side on B11."""
    if lead not in ("左", "右"):
        raise ValueError("先确定本人领滑脚")
    front, rear = ("右", "左") if lead == "左" else ("左", "右")
    detached = (
        "即使中心格正在滑行，本张也已脱板。厚实单板软靴保留自身鞋带和橡胶底，"
        "靴上无固定器的跨脚绑带、底托和高背。仅板上两套空固定器，高背沿同一侧。"
    )

    def glide(back):
        nose, tail = (rear, front) if back else (front, rear)
        view = "后跟侧拍背部" if back else "靴尖侧拍胸前"
        return (f"{view}，本人{lead}脚领滑，在画面{nose}，圆板头向画面{nose}，尾雪向画面{tail}。"
                "只让板底设计出现在滑行底面，板面印花留在固定器所在面。")

    return {
        "B09": glide(False) + "近景刃线斜穿画面，出弯呼气，远侧肩和板尾之间可见雪扇。",
        "B11": glide(True) + "让背部、两处高背和刃痕交代动作，不转头找镜头。",
        "C01": "镜片位置以原片可见度为准，略仰头望向画外，自然露齿笑，保留眼角笑纹。",
        "B05": detached + "扶板时闭唇微笑，身体重心落在画面左靴，后勾靴露出独立鞋底。",
        "B02": detached + "画面右靴在前，左侧空手前摆。右侧前臂连续伸到两扣之间的板边，"
               "手套包住板边，前臂和扣座分开。视线看向雪道，双唇放松。",
        "C02": "眼神落在拉片上，嘴角微提，指尖分别贴合拉片和衣领，内领贴合下颌。",
        "B03": detached + "回眸角度贴近身份原片，按原片笑容开合，留出面颊和肩线之间的空间。",
        "B06": detached + "画面右侧膝盖高，右侧手掌搭高膝。同侧靴底踩实。"
               "画面左膝压出雪窝，左侧空手抛雪，仰头笑，雪粒不挡脸。",
        "B10": glide(False) + f"人物在画面{rear}侧，向{front}侧留出山谷与行进余量，"
               "人物连板约占画高四成，雪迹细窄，侧光勾出轮廓。",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="单板 series 的九格 directions 草稿，参数指本人领滑脚")
    parser.add_argument("--lead", required=True, choices=["左", "右"])
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(directions(args.lead), ensure_ascii=False, indent=2))
