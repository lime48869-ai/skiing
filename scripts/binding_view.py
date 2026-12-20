"""Optional second pass for flattened strap bindings on upright boards."""


def binding_view(packet):
    checks = packet["review_targets"]
    if packet["pose"] not in ("B01", "B03", "B05", "B13") or "bindings" not in checks:
        raise ValueError("仅用于单板档案中竖板正面可见的空扣")
    return ("图1是待修的3∶4照片。只重画两套固定器，保留人物、握点、板形、印花、透视、取景和光影。"
            "图2到4仅供核对原人物正脸、侧脸与全身体型。图5只取空固定器的立体结构和材质。"
            "相机正看竖板，等于从鞋底座上方俯视两套空扣。两个宽鞋底形黑色底盘都平贴在橙色板面上，"
            "能看清每一个宽阔的脚掌垫内部和安装盘。每套两根绑带从底盘一侧跨过空脚垫连接另一侧，"
            "在画面中近似竖向跨过垫面，带子之间看得见脚垫。高背垂直板面向镜头伸出，透视缩短。"
            "避免侧视鞋形剪影，底盘不能以细薄侧边贴板。" + checks["bindings"])


def stripe_view(packet):
    """Only select when the approved design has a single transverse nose stripe."""
    checks = packet["review_targets"]
    if packet["pose"] != "B12" or "surface" not in checks or "bindings" not in checks:
        raise ValueError("仅用于 B12 近端板面横带校正")
    return ("图1是待修的3∶4竖幅照片，图2至4为同一主体原片，图5只取同一块板的横带方向和绑带间距。"
            "只修画面最下方雪板。保持图1的原人物、表情、双靴、空扣状态、山景和取景完全不变。"
            "将板放平，板的长轴横贯画面左右。把原有条纹彻底去掉，恢复底色。"
            "重新只在圆头附近画一条跨板短边的色带，和板长轴垂直，画面中接近竖线，"
            "从靠人物的远侧钢刃一直延伸到靠镜头的近侧钢刃。圆头最末端保留底色。"
            "两空扣各在板腰一侧，间距约肩宽，完整圆头下方露出一小条白雪。"
            + checks["surface"] + checks["bindings"])
