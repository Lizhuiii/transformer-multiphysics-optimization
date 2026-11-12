from __future__ import annotations

import csv
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
FIG = ROOT / "figures"
OUT = ROOT / "paper" / "sections" / "第3章_电磁场模型_江玉婷.docx"
OUT.parent.mkdir(parents=True, exist_ok=True)

BODY_FONT = "宋体"
LATIN_FONT = "Times New Roman"
BLACK = RGBColor(0x00, 0x00, 0x00)
MATH_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"


# ---------- text helpers ----------

def set_run_font(run, size=12, bold=False, latin=LATIN_FONT, east=BODY_FONT, color=BLACK):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    run.font.name = latin
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs"):
        rfonts.set(qn(attr), latin)
    rfonts.set(qn("w:eastAsia"), east)


def body(text, size=12, space_after=4.5, indent=True):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    fmt = p.paragraph_format
    fmt.line_spacing = 1.5
    fmt.space_before = Pt(0)
    fmt.space_after = Pt(space_after)
    if indent:
        fmt.first_line_indent = Pt(size * 2)
    run = p.add_run(text)
    set_run_font(run, size=size)
    return p


def heading(text, level=1):
    p = doc.add_paragraph()
    p.style = doc.styles["Heading 1" if level == 1 else "Heading 2"]
    fmt = p.paragraph_format
    fmt.line_spacing = 1.5
    fmt.space_before = Pt(12 if level == 1 else 9)
    fmt.space_after = Pt(7 if level == 1 else 6)
    fmt.keep_with_next = True
    run = p.add_run(text)
    set_run_font(run, size=15 if level == 1 else 13, bold=True, east="黑体")
    return p


def caption(text, before=4, after=10, keep_next=False):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fmt = p.paragraph_format
    fmt.line_spacing = 1.2
    fmt.space_before = Pt(before)
    fmt.space_after = Pt(after)
    fmt.keep_with_next = keep_next
    run = p.add_run(text)
    set_run_font(run, size=10.5)
    return p


def note(text, before=2, after=10):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    fmt = p.paragraph_format
    fmt.line_spacing = 1.2
    fmt.space_before = Pt(before)
    fmt.space_after = Pt(after)
    run = p.add_run(text)
    set_run_font(run, size=9)
    return p


# ---------- native Word equations ----------

def mr(text, italic=True):
    style = "i" if italic else "p"
    return (
        f'<m:r><m:rPr><m:sty m:val="{style}"/></m:rPr>'
        f'<m:t xml:space="preserve">{text}</m:t></m:r>'
    )


def msup(base, exponent):
    return f"<m:sSup><m:e>{base}</m:e><m:sup>{exponent}</m:sup></m:sSup>"


def msub(base, subscript):
    return f"<m:sSub><m:e>{base}</m:e><m:sub>{subscript}</m:sub></m:sSub>"


def mfrac(numerator, denominator):
    return f"<m:f><m:num>{numerator}</m:num><m:den>{denominator}</m:den></m:f>"


def msqrt(content):
    return (
        "<m:rad><m:radPr><m:degHide m:val=\"1\"/></m:radPr><m:deg/>"
        f"<m:e>{content}</m:e></m:rad>"
    )


def mdelim(content, begin="(", end=")"):
    return (
        f'<m:d><m:dPr><m:begChr m:val="{begin}"/><m:endChr m:val="{end}"/>'
        f"</m:dPr><m:e>{content}</m:e></m:d>"
    )


def mnary(char, lower, upper, content):
    return (
        f'<m:nary><m:naryPr><m:chr m:val="{char}"/><m:limLoc m:val="subSup"/>'
        f"</m:naryPr><m:sub>{lower}</m:sub><m:sup>{upper}</m:sup>"
        f"<m:e>{content}</m:e></m:nary>"
    )


def equation(content, number):
    p = doc.add_paragraph()
    fmt = p.paragraph_format
    fmt.line_spacing = 1.4
    fmt.space_before = Pt(5)
    fmt.space_after = Pt(5)
    fmt.keep_with_next = True

    tab_stops = fmt.tab_stops
    tab_stops.add_tab_stop(Cm(7.9), alignment=1)
    tab_stops.add_tab_stop(Cm(15.9), alignment=2)

    p.add_run("\t")
    omml = f'<m:oMath xmlns:m="{MATH_NS}">{content}</m:oMath>'
    p._p.append(parse_xml(omml))
    tail = p.add_run(f"\t（{number}）")
    set_run_font(tail, size=11)
    return p


# ---------- figures and tables ----------

def figure(path, width_cm, caption_text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fmt = p.paragraph_format
    fmt.space_before = Pt(7)
    fmt.space_after = Pt(2)
    fmt.keep_together = True
    fmt.keep_with_next = True
    run = p.add_run()
    run.add_picture(str(path), width=Cm(width_cm))
    caption(caption_text, before=3, after=10)


def figure_pair(left_path, right_path, width_cm, caption_text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fmt = p.paragraph_format
    fmt.space_before = Pt(7)
    fmt.space_after = Pt(2)
    fmt.keep_together = True
    fmt.keep_with_next = True
    run = p.add_run()
    run.add_picture(str(left_path), width=Cm(width_cm))
    run = p.add_run("    ")
    set_run_font(run, size=10)
    run = p.add_run()
    run.add_picture(str(right_path), width=Cm(width_cm))
    caption(caption_text, before=3, after=10)


def shade(cell, fill):
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:color"), "auto")
    shading.set(qn("w:fill"), fill)
    cell._tc.get_or_add_tcPr().append(shading)


def table(headers, rows, widths, font_size=10, header_fill="E9E9E9", align_left=False, keep_together=False):
    t = doc.add_table(rows=1, cols=len(headers))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.style = "Table Grid"
    t.autofit = False
    tbl_pr = t._tbl.tblPr
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tbl_pr.append(layout)

    header_row = t.rows[0]
    tr_pr = header_row._tr.get_or_add_trPr()
    cant_split = OxmlElement("w:cantSplit")
    tr_pr.append(cant_split)
    header_flag = OxmlElement("w:tblHeader")
    tr_pr.append(header_flag)
    for idx, text in enumerate(headers):
        cell = header_row.cells[idx]
        cell.width = Cm(widths[idx])
        cell.text = ""
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(2)
        run = p.add_run(text)
        set_run_font(run, size=font_size, bold=True, east="黑体")
        shade(cell, header_fill)

    for row_idx, row in enumerate(rows):
        cells = t.add_row().cells
        row_pr = t.rows[-1]._tr.get_or_add_trPr()
        row_pr.append(OxmlElement("w:cantSplit"))
        for idx, value in enumerate(row):
            cells[idx].width = Cm(widths[idx])
            cells[idx].text = ""
            p = cells[idx].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if (align_left and idx == 0) else WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.line_spacing = 1.1
            run = p.add_run(str(value))
            set_run_font(run, size=font_size)
            if keep_together and row_idx < len(rows) - 1:
                p.paragraph_format.keep_with_next = True
    return t


def page_number(paragraph):
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(begin)
    run._r.append(instr)
    run._r.append(end)
    set_run_font(run, size=9)


def read_diagnostics(sample_id):
    with (ROOT / "results" / "femm" / sample_id / "diagnostics.csv").open(
        newline="", encoding="utf-8-sig"
    ) as handle:
        return {row["quantity"]: row["value"] for row in csv.DictReader(handle)}


# ---------- document setup ----------

doc = Document()
section = doc.sections[0]
section.page_width = Cm(21.0)
section.page_height = Cm(29.7)
section.left_margin = Cm(2.5)
section.right_margin = Cm(2.5)
section.top_margin = Cm(2.5)
section.bottom_margin = Cm(2.5)
section.header_distance = Cm(1.4)
section.footer_distance = Cm(1.4)

normal = doc.styles["Normal"]
normal.font.name = LATIN_FONT
normal.font.size = Pt(12)
normal.font.color.rgb = BLACK
normal.element.rPr.rFonts.set(qn("w:eastAsia"), BODY_FONT)
normal.paragraph_format.line_spacing = 1.5

header = section.header.paragraphs[0]
header.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = header.add_run("题目9  数据—物理双驱动的变压器多物理场电磁热耦合优化")
set_run_font(run, size=9)

footer = section.footer.paragraphs[0]
footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
page_number(footer)

with (ROOT / "data" / "fem_results.csv").open(newline="", encoding="utf-8-sig") as fh:
    results = {row["sample_id"]: row for row in csv.DictReader(fh)}
diag = {sid: read_diagnostics(sid) for sid in results}

# ---------- front matter ----------

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_before = Pt(0)
p.paragraph_format.space_after = Pt(4)
run = p.add_run("第3章  变压器电磁场有限元模型")
set_run_font(run, size=18, bold=True, east="黑体")

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(3)
run = p.add_run("成员A（江玉婷）负责章节草稿")
set_run_font(run, size=10.5)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(12)
run = p.add_run("本章公式、表格和图片分别由 code/、data/ 与 figures/ 中的源文件生成。铁损系数待确认，相关总量暂列为待标定量。")
set_run_font(run, size=9, color=RGBColor(0x59, 0x59, 0x59))

body(
    "本章建立变压器二维电磁场有限元模型，目标是把设计变量稳定地映射为磁场、电流密度和损耗，"
    "为温度场计算与代理模型提供样本。模型采用壳式铁心，主、副绕组分别布置在中间柱两侧的窗口内，"
    "用 FEMM 4.2 的时谐磁场求解器计算 50 Hz 下的复数磁矢势，求解后按单元积分提取铁心磁密、"
    "铁心体积和绕组电流密度。铜损按绕组电阻与额定电流独立计算，铁心损耗采用 Steinmetz 形式后处理。"
)

body(
    "本章先说明几何、材料与激励，再给出控制方程、边界条件和损耗口径，最后报告网格无关性、"
    "首批样本结果与模型适用范围。铁心损耗系数尚未由材料数据表确认，因此本章把磁场量、铜损和"
    "铁损空间分布列为已验证结果，把铁损总量列为待标定量，不把未经标定的数值写入优化结论。"
)

# ---------- 3.1 ----------

heading("3.1  几何模型与基本假设", 1)

body(
    "铁心采用单相壳式结构，由中间柱、左右旁柱和上下轭部组成，两个窗口关于中心柱对称。"
    "主绕组和副绕组分别套在中间柱两侧的窗口内，每个窗口沿径向布置内侧主绕组和外侧副绕组，"
    "两层之间保留固定径向气隙。二维剖面沿叠片方向拉伸 0.12 m，用平面模型近似三维叠片铁心。"
)

body(
    "设计变量取中间柱宽度 core_w、窗口高度 window_h、每绕组匝数 turns、导线半径 wire_r "
    "和表面对流系数 h_conv，共 5 个。其余尺寸按固定比例派生，以控制变量维数并保持几何自洽。"
    "设计变量与派生尺寸分别见表 3-1 和表 3-2。"
)

caption("表 3-1  设计变量与取值范围", before=6, after=3)
table(
    ["参数", "符号", "取值范围", "说明"],
    [
        ["中间柱宽度", "core_w", "0.10～0.16 m", "设计变量"],
        ["窗口高度", "window_h", "0.18～0.35 m", "设计变量"],
        ["每绕组匝数", "turns", "200～500", "设计变量"],
        ["导线半径", "wire_r", "0.5～1.2 mm", "设计变量"],
        ["对流系数", "h_conv", "5～25 W/(m²·K)", "设计变量，供 B 使用"],
    ],
    widths=[3.4, 3.2, 5.0, 5.0],
    font_size=9.5,
)
note("注：主、副绕组匝数相同，均取 turns。", before=3, after=8)

caption("表 3-2  派生尺寸与固定参数", before=6, after=3)
table(
    ["参数", "符号", "取值或关系", "说明"],
    [
        ["轭部高度", "yoke_h", "0.60 core_w", "派生量"],
        ["旁柱宽度", "outer_limb_w", "0.60 core_w", "派生量"],
        ["窗口宽度", "window_w", "1.00 core_w", "派生量"],
        ["铁心总高度", "core_h", "window_h + 2 yoke_h", "派生量"],
        ["叠片深度", "stack_depth", "0.12 m", "固定参数"],
        ["绕组间气隙", "winding_gap", "4 mm", "固定参数"],
        ["填充系数", "fill_factor", "0.60", "固定参数"],
    ],
    widths=[3.4, 3.2, 5.0, 5.0],
    font_size=9.5,
)
note("注：派生尺寸随设计变量变化，不需要单独采样。", before=3, after=8)

body(
    "绕组高度取 window_h 减去上下各 10 mm 的绝缘与装配间隙。每个绕组的径向厚度由匝数、"
    "导线截面积和填充系数估算，并要求铜包厚度不超过分配到的绕组槽宽；若不满足，则该设计判为不可行。"
    "该检查在生成有限元模型之前完成，避免无效几何进入求解器。图 3-1 给出 S001 基准设计的二维剖面。"
)

figure(FIG / "fig_03_01_geometry.png", 15.4, "图 3-1  变压器二维几何与绕组布置（S001）")

body(
    "模型采用以下假设：忽略位移电流，按 50 Hz 时谐涡流场处理；铁心使用 M-19 非线性 B-H 曲线；"
    "绕组按均匀化铜块处理；外边界取 A_z = 0；叠片沿平面法向均匀分布；暂不建立外电路，由电流源直接给定安匝。"
)

# ---------- 3.2 ----------

heading("3.2  电磁场控制方程与边界条件", 1)

body("二维平面模型中，磁矢势只有 z 方向分量 A_z(x, y)。忽略位移电流后，时谐 Maxwell 方程可写为")

equation(
    mr("∇") + mr("×") + mdelim(msup(mr("μ"), mr("-1")) + mr("∇") + mr("×") + mr("A"))
    + mr("+j") + mr("ω") + mr("σ") + mr("A=") + msub(mr("J"), mr("s")),
    "3-1",
)

body("展开到二维直角坐标，得到标量形式")

equation(
    mr("−∇·") + mdelim(msup(mr("μ"), mr("-1")) + mr("∇") + msub(mr("A"), mr("z")), "", "")
    + mr("+j") + mr("ω") + mr("σ") + msub(mr("A"), mr("z")) + mr("=")
    + msub(mr("J"), mr("s,z")),
    "3-2",
)

body(
    "其中 μ 为材料磁导率，铁心区按非线性 B-H 曲线取值；σ 为电导率；ω = 2πf 为角频率；"
    "J_s,z 为绕组电流密度。绕组电流通过 FEMM 的电路属性给定，每个绕组块声明匝数和串联方向，"
    "求解器自动把总电流分配到块内各单元。外边界设置 A_z = 0，等价于磁通与边界平行；"
    "铁心与空气、铜与空气的交界面满足磁通连续性条件。"
)

body(
    "求解区域取铁心外廓再向外扩展约 0.8 倍中间柱宽度，以减少远场边界对主磁通的影响。"
    "求解采用一阶三角形单元，FEMM 在单元内对 A_z 作线性插值，单元磁密由 B = ∇ × A 得到。"
    "由于时谐场为复数，单元磁密取相量幅值 |B|。铁心磁密统计量按单元面积加权，"
    "定义为体积平均均方根磁密"
)

equation(
    msub(mr("B"), mr("rms")) + mr("=")
    + msqrt(
        mfrac(mr("1"), msub(mr("V"), mr("core")))
        + mnary("∫", mr("core"), "",
                msup(mdelim(mr("B"), "|", "|"), mr("2")) + mr("dV"))
    ),
    "3-3",
)

body(
    "式中 V_core 为铁心体积，积分用单元质心值和单元面积乘叠片深度近似。最大磁密 B_max 取铁心单元质心 "
    "|B| 的最大值，用于判断局部饱和风险。图 3-2 给出 S001 在中等网格下的剖分。"
)

figure(FIG / "fig_03_02_mesh.png", 6.8, "图 3-2  S001 中等网格剖分（33 475 个单元）")

body(
    "S001 的中等网格共 33 475 个单元、16 881 个节点。铁心与绕组交界面共享节点，磁密和电流密度在界面处"
    "连续插值；外部空气采用较粗网格，以减少远场区域的未知量。铁心、绕组和窗口空气采用不同的最大单元尺寸，"
    "既保证主磁通路径上的分辨率，也控制整体求解规模。"
)

# ---------- 3.3 ----------

heading("3.3  材料、激励与损耗计算", 1)
heading("3.3.1  材料参数", 2)

body(
    "铁心采用 M-19 硅钢。FEMM 材料库给出 47 个 B-H 数据点，初始相对磁导率约 4 416，"
    "饱和段磁密约 2.0 T 以上。与线性 μ_r = 5 000 的简化模型相比，非线性曲线会显著压低高安匝下的磁密，"
    "更接近实际叠片铁心。绕组取铜，电导率 5.8×10⁷ S/m；空气相对磁导率为 1。"
    "铁心电导率仅用于涡流场计算，不直接用于铁损后处理；铁损由独立标定的 Steinmetz 系数计算。"
)

caption("表 3-3  材料参数", before=6, after=3)
table(
    ["区域", "材料", "关键参数", "来源"],
    [
        ["铁心", "M-19 硅钢", "非线性 B-H 曲线，叠片系数 0.98", "FEMM 材料库"],
        ["绕组", "铜", "σ = 5.8×10⁷ S/m", "FEMM 材料库"],
        ["窗口与外部", "空气", "μ_r = 1", "模型设定"],
    ],
    widths=[3.2, 3.4, 7.4, 4.0],
    font_size=10,
)

heading("3.3.2  激励与额定工作点", 2)

body(
    "基准工况取 50 Hz、额定安匝 N I = 1 500 A（RMS）。主绕组两侧电流方向相反，使磁通沿中间柱形成闭合回路；"
    "副绕组在铁心磁场提取阶段开路，避免主、副边安匝相互抵消。若主、副边同时通入反向额定电流，"
    "合成磁动势接近零，铁心磁密会降到 0.01 T 量级，无法代表变压器实际工作状态。"
)

body(
    "副边开路时，铁心由主边励磁建立主磁通，适合提取铁心磁密分布和铁损；铜损则按额定负载下的主、副绕组 "
    "I²R 独立计算。这样磁场计算与损耗口径分开：磁场反映铁心工作点，铜损反映负载损耗，二者在总损耗中相加。"
    "该近似忽略了负载时副边去磁作用对铁心磁密的削弱，会在铁损上偏保守。"
)

body(
    "每个绕组在几何上分成左右两个块，每块匝数为总匝数的一半，两侧电流方向相反。FEMM 返回的电路属性用于核对激励："
    "主边两块电流绝对值均为 5 A，副边为 0 A。图 3-3 给出 S001 的磁密云图，图 3-4 给出铁心区域的磁力线。"
    "磁通主要沿中间柱、上下轭和旁柱闭合，窗口内漏磁较小，符合壳式铁心的预期路径。"
)

figure_pair(
    FIG / "fig_03_03_bfield.png",
    FIG / "fig_03_04_fluxlines.png",
    7.0,
    "图 3-3  S001 电磁场分布：(a) 磁密幅值；(b) 铁心磁力线",
)

heading("3.3.3  铜损计算", 2)

body(
    "绕组按均匀化铜块处理，单根导线半径为 wire_r，每绕组匝数为 turns。单匝平均长度由中间柱宽度、"
    "绕组径向厚度和窗口高度估算。单绕组电阻为"
)

equation(
    msub(mr("R"), mr("w")) + mr("=")
    + mfrac(
        msub(mr("ρ"), mr("Cu")) + mr("N") + msub(mr("l"), mr("mean")),
        mr("π") + msup(msub(mr("r"), mr("w")), mr("2")),
    ),
    "3-4",
)

body("额定负载下主、副绕组铜损之和为")

equation(
    msub(mr("P"), mr("Cu")) + mr("=2") + msup(msub(mr("I"), mr("rms")), mr("2"))
    + msub(mr("R"), mr("w")),
    "3-5",
)

body(
    "其中 I_rms = 1 500 / turns 为主边额定电流，副边按相同匝数和相同电流计入。"
    "铜损为解析计算，不依赖有限元网格，因此网格收敛检查中 P_Cu 保持不变。"
    f"S001 的铜损为 {float(results['S001']['P_cu']):.2f} W，与 I²R 估算一致。"
)

heading("3.3.4  铁心损耗", 2)

body("铁心损耗分为磁滞损耗和涡流损耗，采用 Steinmetz 经验式按单元积分")

equation(
    msub(mr("p"), mr("hyst")) + mr("=") + msub(mr("k"), mr("h")) + mr("f")
    + msup(mr("B"), mr("α")) + mr(",   ")
    + msub(mr("p"), mr("eddy")) + mr("=") + msub(mr("k"), mr("e"))
    + msup(mr("f"), mr("2")) + msup(mr("B"), mr("2")),
    "3-6",
)

equation(
    msub(mr("P"), mr("core")) + mr("=")
    + mnary("∫", mr("core"), "", msub(mr("p"), mr("hyst")) + mr("dV"))
    + mr(",   ")
    + msub(mr("P"), mr("eddy")) + mr("=")
    + mnary("∫", mr("core"), "", msub(mr("p"), mr("eddy")) + mr("dV")),
    "3-7",
)

body(
    "总损耗为 P_total = P_core + P_eddy + P_Cu。k_h、α、k_e 必须由 M-19 硅钢数据表或老师给定参数标定，"
    "仓库不填猜测值。当前模型中这三项系数尚未确认，因此程序仍导出 B_max、B_rms、铁心体积和 P_Cu，"
    "但把 P_core、P_eddy、P_total 写为 nan，并把 valid 置 0。"
)

body(
    "为了让损耗空间分布仍可用于论文分析，图 3-5 给出归一化涡流损耗密度 p_e / p_e,max 的分布。"
    "该图只使用 B² 的相对大小，不引入未标定的 k_e，因此可以说明损耗热点位置，但不能读取绝对损耗值。"
    "铁心窗口角部和轭部拐角出现局部高损耗区，这是后续优化倒角或调整轭部比例的主要依据。"
)

figure(FIG / "fig_03_05_eddy_density.png", 11.2, "图 3-5  归一化涡流损耗密度分布（B² 代理）")

body(
    "表 3-4 汇总首批 5 组样本的电磁结果。所有样本的 B_max 在 2.43～2.54 T 之间，B_rms 在 1.57～1.65 T 之间，"
    "说明在 1 500 A 安匝下铁心已进入饱和段。该工作点能暴露饱和对设计的影响，但也压缩了不同设计之间的磁密差异。"
    "后续若需要比较铁损优化效果，建议在 600～900 A 安匝范围内补充一组低饱和样本，作为灵敏度分析的对照。"
)

caption("表 3-4  首批样本电磁计算结果（中等网格）", before=6, after=3)
sample_ids = sorted(results)
quantity_rows = [
    ("B_max (T)", "B_max", 1.0, 3),
    ("B_rms (T)", "B_rms_T", 1.0, 3),
    ("V_core (10⁻³ m³)", "core_volume_m3", 1e3, 3),
    ("P_Cu (W)", "P_cu", 1.0, 1),
    ("J_max (A/mm²)", "J_max", 1e-6, 2),
]
sample_rows = []
for label, key, scale, digits in quantity_rows:
    values = []
    for sid in sample_ids:
        source = results[sid] if key in results[sid] else diag[sid]
        values.append(f"{float(source[key]) * scale:.{digits}f}")
    sample_rows.append([label] + values)
table(
    ["指标"] + sample_ids,
    sample_rows,
    widths=[3.6, 2.4, 2.4, 2.4, 2.4, 2.4],
    font_size=9.5,
)
note("注：铁损系数未标定，P_core、P_eddy、P_total 暂不列入本表；valid = 0。", before=3, after=8)

# ---------- 3.4 ----------

heading("3.4  网格无关性与模型验证", 1)

body(
    "网格无关性以 S001 为对象，保持几何、材料和激励不变，只改变各区域最大单元尺寸。"
    "粗、中、细三套网格的铁心单元尺寸分别为 8 mm、4 mm、2 mm，绕组为 8 mm、4 mm、2.5 mm，"
    "窗口空气为 15 mm、10 mm、7 mm，外部空气为 25 mm、20 mm、15 mm。"
)

body(
    "第一轮检查发现，网格尺寸参数没有真正生效，三套网格生成了完全相同的模型文件。原因是 FEMM 的 "
    "mi_setblockprop 第二个参数 automesh 被设为 1，求解器自动决定网格密度，忽略了 meshsize。"
    "把 automesh 改为 0 后，三套网格分别生成 14 825、33 475 和 101 800 个单元，"
    "求解时间和结果差异才恢复正常。该问题已写入 code/README.md，避免后续批量计算重复出错。"
)

body(
    "表 3-5 给出三套网格的结果。以细网格为基准，中等网格的 B_max 偏差 2.27%，B_rms 偏差 0.05%，"
    "铁心体积和铜损不变。B_max 对局部网格更敏感，因为它是单元质心最大值；B_rms 是体积平均量，"
    "收敛更快。两者均小于 3% 判据，因此后续批量样本采用中等网格。"
)

caption("表 3-5  S001 网格无关性检查", before=6, after=3)
mesh_rows = []
with (ROOT / "data" / "mesh_convergence.csv").open(newline="", encoding="utf-8-sig") as fh:
    for row in csv.DictReader(fh):
        mesh_rows.append([
            row["mesh"],
            f"{float(row['B_max_T']):.4f}",
            f"{float(row['B_rms_T']):.4f}",
            f"{float(row['P_cu_W']):.2f}",
        ])
table(
    ["网格", "B_max (T)", "B_rms (T)", "P_Cu (W)"],
    mesh_rows,
    widths=[3.4, 4.2, 4.2, 4.2],
    font_size=10,
)

figure(FIG / "fig_03_06_mesh_convergence.png", 11.2, "图 3-6  中等网格相对细网格的偏差")

body(
    "除网格检查外，模型还做了三项一致性验证。第一，主边左右两块电流绝对值均为 5 A，方向相反，"
    "副边电流为 0 A，说明电路属性按预期施加。第二，铁心体积与几何计算值一致，S001 为 0.016 31 m³，"
    "没有出现零体积或重复计数。第三，所有磁场量和铜损均为非负有限值，未出现求解发散。"
)

body(
    "模型的主要局限有三点。第一，二维平面模型忽略端部漏磁和绕组端部散热，铁心损耗和温度会与三维结果存在偏差，"
    "需要用三维修正系数补偿。第二，副边开路提取铁心磁场，未计及负载去磁，铁损偏保守。"
    "第三，铁损系数尚未标定，当前只能比较磁场和铜损，不能给出绝对铁损和总损耗。"
    "这三点将在第 5 章讨论误差来源时统一说明。"
)

# ---------- 3.5 ----------

heading("3.5  本章小结", 1)

body(
    "本章建立了变压器二维时谐电磁场模型，完成了几何参数化、M-19 非线性材料设置、主副绕组激励和损耗后处理。"
    "模型在 S001 上完成真实 FEMM 求解，并通过粗、中、细三套网格验证：中等网格相对细网格的 B_rms 偏差为 0.05%，"
    "B_max 偏差为 2.27%，满足 3% 判据。首批 5 组样本的 B_max 为 2.43～2.54 T，B_rms 为 1.57～1.65 T，"
    "铜损为 52.0～437.6 W，电流密度为 0.66～9.55 A/mm²。"
)

body(
    "当前阻塞是 M-19 的 k_h、α、k_e 尚未确认，铁损总量和 valid 标志不能闭合。下一步需要向老师或材料数据表"
    "确认这三个系数及其适用频率范围，再重跑 5 组样本并补入 data/fem_results.csv。系数确认前，"
    "C 的代理模型应只使用 B_max、B_rms、P_Cu、J_max 等已验证字段，不把 nan 损耗作为训练标签。"
)

sec36 = heading("3.6  本章交付物与复现命令", 1)
sec36.paragraph_format.page_break_before = True

body(
    "本章使用的脚本、数据与图表均已纳入仓库。组员复现时，在仓库根目录按以下顺序执行即可。"
)

caption("表 3-6  成员 A 交付文件", before=6, after=3, keep_next=True)
table(
    ["文件", "作用"],
    [
        ["code/em_model.py", "设计变量、几何派生关系与可行性检查"],
        ["code/build_femm_model.py", "生成 FEMM 模型、求解并导出磁场与损耗"],
        ["code/run_batch.py", "批量运行样本并合并 data/fem_results.csv"],
        ["code/mesh_convergence.py", "粗、中、细三套网格求解与偏差统计"],
        ["code/plot_femm_fields.py", "生成网格、磁密、磁力线和损耗密度图"],
        ["data/design_samples.csv", "首批 5 组设计变量"],
        ["data/fem_results.csv", "电磁结果总表，温度列由 B 填写"],
        ["data/mesh_convergence.csv", "S001 网格无关性结果"],
    ],
    widths=[6.4, 10.6],
    font_size=9.5,
    align_left=True,
    keep_together=True,
)

body("复现单工况：", indent=False, space_after=2)
p = doc.add_paragraph()
p.paragraph_format.left_indent = Cm(0.8)
p.paragraph_format.space_after = Pt(5)
run = p.add_run("python code/build_femm_model.py --sample-id S001 --mesh medium --figures --run")
run.font.name = "Consolas"
run.font.size = Pt(9.5)

body("批量计算 5 组样本并更新总表：", indent=False, space_after=2)
p = doc.add_paragraph()
p.paragraph_format.left_indent = Cm(0.8)
p.paragraph_format.space_after = Pt(5)
run = p.add_run("python code/run_batch.py --mesh medium --keep-going")
run.font.name = "Consolas"
run.font.size = Pt(9.5)

body("网格无关性与出图：", indent=False, space_after=2)
p = doc.add_paragraph()
p.paragraph_format.left_indent = Cm(0.8)
p.paragraph_format.space_after = Pt(5)
run = p.add_run("python code/mesh_convergence.py --sample-id S001")
run.font.name = "Consolas"
run.font.size = Pt(9.5)
p = doc.add_paragraph()
p.paragraph_format.left_indent = Cm(0.8)
p.paragraph_format.space_after = Pt(5)
run = p.add_run("python code/plot_femm_fields.py --case results/femm/S001")
run.font.name = "Consolas"
run.font.size = Pt(9.5)

body(
    "铁损系数确认后，在批量命令中追加 --core-kh、--core-alpha、--core-ke 三个参数，"
    "程序会把 P_core、P_eddy、P_total 写入结果表，并把 valid 置为 1。系数确认前，"
    "请勿把含 nan 的行用于代理模型训练。"
)

doc.save(OUT)
print(OUT)
