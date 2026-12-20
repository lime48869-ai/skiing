"""Read the Markdown pose cards and print a shoot plan. No image calls or writes."""
import argparse
from pathlib import Path
import sys
from typing import NamedTuple


class Card(NamedTuple):
    code: str
    name: str
    action: str
    frame: str
    pose: str
    camera: str
    reject: str


CATALOG = Path(__file__).resolve().parents[1] / "references" / "poses.md"
GEAR = {"board": "B", "ski": "S"}
# Entries are arranged row by row, not in order of generation.
LAYOUTS = {
    ("board", "portrait"): "B03 C01 B05 B02 B04 C02 B07 B06 B08",
    ("board", "motion"): "B10 C01 B05 B02 B09 C02 B03 B06 B04",
    ("ski", "portrait"): "S04 C01 S05 S02 S03 C02 S01 S08 S07",
    ("ski", "motion"): "S10 C01 S03 S02 S09 C02 S04 S05 S07",
    ("board", "series"): "B11 C01 B05 B02 B09 C02 B03 B06 B10",
    ("ski", "series"): "S11 C01 S03 S02 S09 C02 S04 S05 S12",
}
MOTION_LAYOUTS = ("motion", "series")
TEMPLATES = {
    "magazine-blue": "钴蓝天空，林线压低，侧上方日光，雪面反光补脸，暗部保留布料纹理和蓝色雪影，克制真实的户外运动杂志刊片质感。",
    "trendy-wide-snow": "深钴蓝通透晴空，远处雪峰与低林线，强侧逆日光勾亮轮廓，雪面反光补脸，饱满色块与冷蓝雪影形成对比，保留高光雪纹和织物细节。",
    "dark-grain-cool": "高对比冷冽户外时装质感，硬朗侧逆光刻画雪服褶皱与冷灰蓝雪影，细腻胶片颗粒，同时保留暗部衣料与真实肤色层次。",
    "sunset-glow": "单一低太阳从远方山脊探出并避开头盔，天空由冷蓝渐变至浅金暖色，向光肩缘、发丝与雪面透亮，前景拉出背光冷蓝长影，严禁叠加第二光源。",
}
DAYTIME_TEMPLATES = frozenset({"magazine-blue", "trendy-wide-snow", "dark-grain-cool"})


def load_cards(path=CATALOG):
    cards = {}
    for n, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.startswith("|") or line.startswith(("|编号|", "|---")):
            continue
        fields = [v.strip() for v in line.strip("|").split("|")]
        if len(fields) != len(Card._fields) or not all(fields):
            raise ValueError(f"动作表第 {n} 行字段缺失或多余")
        c = Card(*fields)
        if (c.code in cards or len(c.code) != 3 or c.code[0] not in "BSC"
                or not c.code[1:].isdigit() or c.action not in {"静止", "步行", "滑行"}
                or c.frame not in {"近景", "中景", "全身", "环境"}):
            raise ValueError(f"动作表第 {n} 行编号重复或分类有误")
        cards[c.code] = c
    if not cards:
        raise ValueError("没有动作卡")
    return cards


def select(cards, gear, codes, motion=False):
    if len(codes) not in (1, 9) or len(set(codes)) != len(codes):
        raise ValueError("请指定一张，或九张不同的动作卡")
    chosen = []
    for code in codes:
        if code not in cards:
            raise ValueError(f"{code} 未收录，请进入定制动作流程")
        c = cards[code]
        if c.code[0] not in (GEAR[gear], "C"):
            raise ValueError(f"{code} 与雪具不符")
        if c.action == "滑行" and not motion:
            raise ValueError(f"{code} 是滑行照，确认需要滑行后使用 --motion")
        chosen.append(c)
    return chosen


def brief(c):
    lines = [c.pose, c.camera]
    if c.action == "步行":
        lines.append("核对画面右手负重、右脚在前、左空手前摆、左后跟抬起。镜像构图须整组反转。")
    if c.action == "滑行":
        lines.append("头盔戴妥，雪镜覆眼。核对刃、雪痕、喷雪起点和运动方向。")
    if c.code.startswith("C"):
        lines.append("确认双手可用，画外装备沿用原片，画外接触点不可验。")
    lines.append("退回条件包括" + c.reject)
    return "\n".join(lines)


def camera_for(c, template, view):
    if c.code == "B09" and view == "deck":
        return "斜前方稍高俯看板面，保留双手和板头，出弯前方留白。"
    if template == "trendy-wide-snow" and c.code in ("B09", "B13", "S09", "B04"):
        return c.camera + "21-24mm 广角，脸避开画面边缘，借前景加强纵深。"
    return c.camera


def snow_for(c):
    if c.action == "步行":
        return "只有后靴蹬雪处少量松雪，空中清澈。"
    if c.action == "滑行":
        return ("雪尘仅在板尾贴地微扬，保持山谷清透。" if c.frame == "环境"
                else "逆光雪粒从受力刃后方散开，留出固定器和靴子轮廓。")
    if c.code in ("C03", "B06", "B13"):
        return ""  # The pose already specifies a source.
    return "空气清澈静止，只有衣料上零星附雪，不复制其他镜头的雪雾。"


def single_prompt(shots, gear, lock, blue_sky=False, view=None, template=None):
    """Render only the requested frame. Keep review notes out of the model input."""
    if len(shots) != 1 or not lock.strip():
        raise ValueError("单张提示词需一个编号和非空的 --lock 保持项文件")
    c = shots[0]
    if view and (c.code != "B09" or view not in ("deck", "edge")):
        raise ValueError("--view 仅供 B09 选择 deck 或 edge")
    if template is not None and template not in TEMPLATES:
        raise ValueError(f"未知视觉模板：{template}")
    if (blue_sky or template is not None) and c.code == "C04":
        raise ValueError("夜场动作不能同时指定蓝天日照或日间、日落模板")
    parts = [
        "仅输出一张独立的 3∶4 竖幅摄影作品。以原片为身份依据，造型参考只用服饰与器材，机位参考只取构图和光影。",
        lock.strip(),
        "保留本人自然肤质、表情纹理、原有体型厚度、近视眼镜（如有）和可见的服饰侧别。头随动作与胸肩协调，保暖内领贴合颈根，下颌有自然投影。",
        ("仅拍上身，板靴留在画外。" if c.frame == "近景" else
         "沿用同一块单板。" if gear == "board" else "沿用同一对双板。"),
        c.pose, camera_for(c, template, view),
    ]
    if template is not None:
        if c.code == "S12" and template in DAYTIME_TEMPLATES:
            parts.append("蓝天向山脊处的浅金色渐变，保留冷蓝雪影与单一低太阳逆光。")
        else:
            parts.append(TEMPLATES[template])
    elif blue_sky and c.code == "S12":
        parts.append("蓝天向山脊处的浅金色渐变，保留冷蓝雪影。")
    elif blue_sky:
        parts.append("钴蓝天空，林线压低，侧上方日光，雪面反光补脸，暗部保留布料纹理和蓝色雪影。")
    if snow := snow_for(c):
        parts.append(snow)
    if c.action == "滑行":
        parts.append("扣好头盔，雪镜覆眼，唯一一副雪镜的鼻托贴鼻梁，双眼完全藏在镜片后，盔顶空出。衣料顺风。")
        if gear == "ski":
            parts.append("两手各持一根足长细杖。逐根从握把接到雪篮，未入雪的末端露出篮后的短金属尖。近杖若与雪板投影相交，保持杖杆在前景连续通过。")
        else:
            parts.append("单板两靴横置，双手空出平衡。依身体侧别保留饰物，换机位仍沿用原领先脚。")
    else:
        parts.append("忽略自拍探头和广角变形。保留脸宽与眼距，按同角度参考还原眼线、鼻底、唇缝和下巴的相对位置。尊重遮挡，勿为露出眉眼压短脸或抬高整颗头。")
    if c.code == "B09":
        if view == "deck":
            parts.append("镜头稍高看板面。两处扣座、板头图案与尾标始终在同一面，可见图案随透视缩短。")
        else:
            parts.append("从脚尖侧贴雪斜仰拍后刃转弯。近处圆板头透视放大，尾端向远处收小。远侧后刃切雪，近侧前刃抬起，露出连续板底，正面图案自然隐去。坡面沿两靴下方的受力刃形成连续浅沟和接触影，只有板端自然翘起。")
    if c.code == "S09":
        parts.append("让外板承重处向弯外带起一扇飞雪，根部浓密，离刃越远越稀，近镜只留少量失焦雪点。两杖末端与两板尖错开，边缘留余量。")
    if c.code == "B07":
        parts.append("板底按已知资料呈现，未知时按本组约定处理。双手露出握点，近侧手指绕到板后。")
    return "\n".join(parts)


def main():
    p = argparse.ArgumentParser(description="按雪具查询动作、输出单张或九宫格拍摄计划")
    p.add_argument("--gear", choices=GEAR, required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--list", action="store_true", help="列出全部兼容卡，含滑行")
    g.add_argument("--grid", action="store_true", help="九宫格，默认无滑行")
    g.add_argument("--ids", nargs="+", metavar="ID", help="一张或按格位指定九张")
    p.add_argument("--motion", action="store_true", help="允许滑行，九宫格使用运动版")
    p.add_argument("--series", action="store_true", help="与 --grid --motion 同用，安排三格滑行，双板含山脊逆光")
    p.add_argument("--lock", type=Path, help="本地 UTF-8 人物、装备、场景保持项")
    p.add_argument("--prompt", action="store_true", help="用一张卡与保持项输出生图提示词")
    p.add_argument("--blue-sky", action="store_true", help="采用蓝天低林线风格")
    p.add_argument("--template", choices=sorted(TEMPLATES), help="视觉风格模板（配合 --prompt 使用）")
    p.add_argument("--view", choices=("deck", "edge"), help="B09 板面或立刃视角，默认立刃")
    args = p.parse_args()
    if args.series and not (args.grid and args.motion):
        p.error("--series 需同时使用 --grid --motion")
    if args.prompt and not args.ids:
        p.error("--prompt 只能配合 --ids 指定单张")
    if (args.view or args.blue_sky or args.template) and not args.prompt:
        p.error("镜头、光线或模板参数需要 --prompt")
    try:
        cards = load_cards()
        if args.list:
            for c in cards.values():
                if c.code[0] in (GEAR[args.gear], "C"):
                    print(c.code, c.name, c.action, c.frame)
            return
        style = "series" if args.series else "motion" if args.motion else "portrait"
        codes = args.ids or LAYOUTS[args.gear, style].split()
        shots = select(cards, args.gear, codes, args.motion)
        lock = args.lock.read_text(encoding="utf-8-sig").strip() if args.lock else ""
        if args.lock and not lock:
            raise ValueError("保持项文件为空")
        if args.prompt:
            print(single_prompt(shots, args.gear, lock, args.blue_sky, args.view, args.template))
            return
    except (ValueError, OSError) as exc:
        p.error(str(exc))
    gear = "单板，一块板、两处固定器" if args.gear == "board" else "双板，两支板各配一套固定器"
    print("# 拍摄计划 · " + gear)
    print(lock or "执行前从原片补全本人特征、服装、板头板尾标记、地点和光向。")
    print("每张独立引用原片，沿用脸部纵向比例、自然肤质和高领护颈。禁止把整个计划作为一张拼图生成。")
    if len(shots) == 9:
        print("\n按行排版，中心格先试拍，其余逐张保存复核。")
        for i in range(0, 9, 3):
            print("　".join(c.code + " " + c.name for c in shots[i:i+3]))
    for i, c in enumerate(shots, 1):
        print(f"\n## {i:02} {c.code} {c.name} · {c.action} · {c.frame}")
        print(brief(c))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
