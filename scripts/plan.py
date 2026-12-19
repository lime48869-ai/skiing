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
}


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


def main():
    p = argparse.ArgumentParser(description="按雪具查询动作、输出单张或九宫格拍摄计划")
    p.add_argument("--gear", choices=GEAR, required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--list", action="store_true", help="列出全部兼容卡，含滑行")
    g.add_argument("--grid", action="store_true", help="九宫格，默认无滑行")
    g.add_argument("--ids", nargs="+", metavar="ID", help="一张或按格位指定九张")
    p.add_argument("--motion", action="store_true", help="允许滑行，九宫格使用运动版")
    p.add_argument("--lock", type=Path, help="本地 UTF-8 人物、装备、场景保持项")
    args = p.parse_args()
    try:
        cards = load_cards()
        if args.list:
            for c in cards.values():
                if c.code[0] in (GEAR[args.gear], "C"):
                    print(c.code, c.name, c.action, c.frame)
            return
        style = "motion" if args.motion else "portrait"
        codes = args.ids or LAYOUTS[args.gear, style].split()
        shots = select(cards, args.gear, codes, args.motion)
        lock = args.lock.read_text(encoding="utf-8-sig").strip() if args.lock else ""
        if args.lock and not lock:
            raise ValueError("保持项文件为空")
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
