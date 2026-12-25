"""Draw the public five-bar example. From the source root run python -B docs/demo/render.py."""
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from mechrunbook.synthesis import fivebar


def solve():
    request = json.loads((ROOT / "examples/synthesis/fivebar.json").read_bytes())
    result = fivebar(request)
    if result["selected"] != "G001":
        raise ValueError("The teaching case no longer selects G001.")
    row = next(c for c in result["candidates"] if c["id"] == result["selected"])
    # Fixed plot ranges, dimension arrows and labels are for this teaching case only.
    if (result["status"] != "UNVERIFIED"
            or row["geometry"] != dict(base_mm=100, crank_mm=32, rod_mm=80, elbows=[1, -1])
            or request["points_mm"] != [[50, 75], [38, 68], [57, 80], [50, 75]]
            or request["durations_s"] != [1.2, 1.5, 0.9] or request["steps"] != 16
            or row["max_residual_mm"] > 1e-9):
        raise ValueError("Example changed. Check the figure before publishing.")
    return result, row


INK, WHITE, MUTED = "#091825", "#f3f8ff", "#aac3d8"
SIDES, GOLD = ("#50ead4", "#74b4ff"), "#ffbd56"


def xy(point):
    """Place A at (148, 376), scale at 4 px/mm, positive y up."""
    return 148 + 4*point[0], 376 - 4*point[1]


def draw(result, row, animate=False):
    frames = row["frames"]
    times = [f["t_s"] for f in frames]
    duration = times[-1]
    keys = ";".join(f"{t/duration:.9g}" for t in times)
    parts = []
    put = parts.append

    def label(x, y, size, text, color=WHITE, anchor="start"):
        put(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" fill="{color}">{text}</text>')

    def path(d, color, width, dash=""):
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        put(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}"{extra}/>')

    def circle(radius, color):
        put(f'<circle r="{radius}" fill="{color}"/>')

    def motion(name, transform, values):
        # Every moving group keeps its real first pose in readers that skip SMIL.
        # Discrete timing avoids stretching a link between sampled configurations.
        values = [" ".join(f"{v:.4f}" for v in coords) for coords in values]
        put(f'<g id="{name}" transform="{transform}({values[0]})">')
        if animate:
            put(f'<animateTransform attributeName="transform" type="{transform}" '
                f'calcMode="discrete" dur="{duration:g}s" repeatCount="indefinite" '
                f'keyTimes="{keys}" values="{";".join(values)}"/>')

    def pin(size, color):
        for ratio, fill in [(1, INK), (.88, color), (.73, INK), (.51, WHITE), (.23, INK)]:
            circle(round(size*ratio, 2), fill)

    def bar(length, width, color):
        d = f"M0 0H{length}"
        path(d, INK, width+8)
        path(d, color, width)
        path(f"M26 0H{length-26}", "#1b435b", width*.43)
        path(f"M26 -2H{length-26}", "#092231", 3)

    put('<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="472" viewBox="0 0 1080 472" '
        'font-family="Arial, sans-serif" font-weight="bold" stroke-linecap="round" stroke-linejoin="round">')
    put('<title>Five-bar synthesis, G001</title>')
    put('<desc>Two cranks move the tip along three straight strokes. The plot shows the sampled '
        'crank angles over one cycle. Assumed inputs keep the result unverified.</desc>')
    put(f'<rect width="1080" height="472" fill="{INK}" rx="18"/>')
    path("".join(f"M{x} 12V460" for x in range(28, 670, 40))
         + "".join(f"M12 {y}H670" for y in range(16, 465, 40)), "#132b3d", 1)
    path("M685 30V442", "#25425a", 2)
    label(34, 56, 36, row["id"])
    label(34, 91, 25, "5-BAR", MUTED)

    # Ground, fixed supports and dimension.
    path("M98 376H598", "#42617a", 5)
    for x in (148, 548):
        put(f'<g transform="translate({x} 376)">')
        put('<path d="M-38 20L-13 -17H13L38 20Z" fill="#6a879d"/>')
        path("M-40 20H40", WHITE, 3)
        path("".join(f"M{j} 23l-8 9" for j in range(-28, 40, 12)), MUTED, 2)
        path("M0 39V70", MUTED, 1.5)
        put('</g>')
    path("M148 432H270M426 432H548M167 426L148 432L167 438M529 426L548 432L529 438", MUTED, 2.5)
    label(348, 442, 31, "100 mm", WHITE, "middle")

    # The two extreme poses and sampled end-effector trajectory.
    for f in frames[16:33:16]:
        c, d = map(xy, f["elbows_mm"])
        points = [(148, 376), c, xy(f["point_mm"]), d, (548, 376)]
        path("M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in points), "#57758e", 3, "8 8")
        for x, y in (c, d):
            put(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="8" fill="{INK}" stroke="#57758e" stroke-width="3"/>')

    tips = [xy(f["point_mm"]) for f in frames]
    for i, color in enumerate(SIDES):
        origin = 148 + 400*i
        elbows = [xy(f["elbows_mm"][i]) for f in frames]
        put(f'<g transform="translate({origin} 376)">')
        motion(f"crank-{i}", "rotate", [(-f["q_deg"][i],) for f in frames])
        bar(128, 36, color)
        put('</g>')
        pin(28, color)
        put('</g>')
        motion(f"elbow-{i}", "translate", elbows)
        motion(f"rod-{i}", "rotate", [(math.degrees(math.atan2(py-y, px-x)),)
                                     for (px, py), (x, y) in zip(tips, elbows)])
        bar(320, 25, color)
        put('</g>')
        pin(24, color)
        put('</g>')

    route = "M" + "L".join(f"{x:g} {y:g}" for x, y in tips[16::16]) + "Z"
    path(route, INK, 7)
    path(route, GOLD, 3.5)
    path("M278 73L354 25M286 55L278 73L298 75M334 23L354 25L346 43", GOLD, 4)
    motion("tip", "translate", tips)
    pin(26, GOLD)
    put('</g>')

    # Angle vs time. The cursor uses the exact same samples as the mechanism.
    label(719, 60, 35, "Crank angle")
    chart_x = [796 + 245*t/duration for t in times]
    for angle in (60, 100, 140):
        y = 342 - 1.7*angle
        label(778, y+9, 26, f"{angle}°", MUTED, "end")
        path(f"M796 {y}H1041", "#304b62", 2)
    for x in chart_x[::16]:
        path(f"M{x:.2f} 88V266", "#304b62", 2)
    label(796, 301, 25, "0", MUTED, "middle")
    label(1043, 301, 25, f"{duration:g} s", MUTED, "end")
    motion("cursor", "translate", [(x, 0) for x in chart_x])
    path("M0 88V266", WHITE, 2, "4 6")
    put('</g>')
    for i, color in enumerate(SIDES):
        curve = [(x, 342 - 1.7*f["q_deg"][i]) for x, f in zip(chart_x, frames)]
        path("M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in curve), color, 5)
        motion(f"sample-{i}", "translate", curve)
        circle(11, INK)
        circle(8, color)
        put('</g>')
    path("M719 324H1043", "#304b62", 2)
    matched, total = len(result["technical_matches"]), len(result["candidates"])
    label(719, 385, 56, f"{matched}/{total}")
    label(817, 383, 34, "matched", MUTED)
    label(719, 437, 39, result["status"], GOLD)
    put("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    case = solve()
    for filename, moving in (("fivebar.svg", False), ("fivebar-motion.svg", True)):
        (HERE / filename).write_text(draw(*case, animate=moving), encoding="utf-8", newline="\n")
