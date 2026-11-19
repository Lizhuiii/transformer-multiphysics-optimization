"""Build member A chapters from Markdown with native Word equations.

Requires Pandoc and python-docx. Run from the repository root:
  python paper/build_member_a_chapters.py --chapter all
Existing field results are explicitly labelled historical in the source text.
"""
from __future__ import annotations
import argparse
import subprocess
from pathlib import Path
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT

ROOT=Path(__file__).resolve().parents[1]
SECTIONS=ROOT/'paper/sections'
STEMS={2:'第2章_问题描述与总体方案_江玉婷',3:'第3章_电磁场模型_江玉婷'}

def font(style,name='Times New Roman',east='Noto Serif CJK SC',size=11):
    style.font.name=name;style.font.size=Pt(size);style.font.color.rgb=RGBColor(0,0,0)
    style.element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'),east)

def style_by_name(doc, name):
    return next(s for s in doc.styles if s.name == name or s.style_id == name.replace(" ", ""))

def format_document(path):
    doc=Document(path)
    for section in doc.sections:
        # Match the existing course chapter's A4 page format.
        section.page_width=Cm(21);section.page_height=Cm(29.7)
        section.left_margin=section.right_margin=Cm(2.3)
        section.top_margin=section.bottom_margin=Cm(2.2)
        p=section.footer.paragraphs[0];p.alignment=WD_ALIGN_PARAGRAPH.CENTER
        fld=OxmlElement('w:fldSimple');fld.set(qn('w:instr'),'PAGE');p._p.append(fld)
    for name in ['Normal','Body Text','First Paragraph','Caption','Image Caption','Table Caption','Bibliography']:
        try:st=style_by_name(doc,name)
        except StopIteration:continue
        font(st,size=11 if name not in ['Caption','Bibliography'] else 9.5)
        st.paragraph_format.line_spacing=1.15
        st.paragraph_format.space_after=Pt(6)
    for name in ['Title','Heading 1','Heading 2']:
        st=style_by_name(doc,name);font(st,east='Noto Sans CJK SC',size={'Title':18,'Heading 1':14,'Heading 2':12}[name])
        st.font.bold=True
        st.paragraph_format.space_before=Pt(12 if name!='Title' else 0)
        st.paragraph_format.space_after=Pt(7)
        st.paragraph_format.keep_with_next=True
    style_by_name(doc,'Title').paragraph_format.alignment=WD_ALIGN_PARAGRAPH.CENTER
    for p in doc.paragraphs:
        if p.style.name in ('Body Text','Normal','First Paragraph') and p.text.strip():
            p.paragraph_format.alignment=WD_ALIGN_PARAGRAPH.LEFT
            if not p.text.startswith(('表','[','图')):p.paragraph_format.first_line_indent=Pt(22)
        if p.text.startswith('表'):
            p.paragraph_format.alignment=WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.keep_with_next=True
        if p._p.getnext() is not None and p._p.getnext().xpath('.//*[local-name()="oMath"]'):
            p.paragraph_format.keep_with_next=True
        if p.style.name in ('Image Caption','Caption'):
            p.paragraph_format.alignment=WD_ALIGN_PARAGRAPH.CENTER
            for run in p.runs:run.font.italic=False
        if p._p.xpath('.//w:drawing'):
            p.paragraph_format.alignment=WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.keep_with_next=True
        if p.text.startswith('['):
            p.paragraph_format.alignment=WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.first_line_indent=Pt(0)
            p.paragraph_format.line_spacing=1.15
            for run in p.runs:run.font.size=Pt(9)
        if p._p.xpath('.//m:oMath'):
            p.paragraph_format.first_line_indent=Pt(0)
            p.paragraph_format.space_before=Pt(5);p.paragraph_format.space_after=Pt(7)
    for table in doc.tables:
        table.alignment=WD_TABLE_ALIGNMENT.CENTER;table.autofit=False
        cols=len(table.columns)
        widths=([3.2,3.4,5.8,4.0] if cols==4 else [3.6,4.8,8.0])
        if cols not in (3,4):widths=[16.4/cols]*cols
        for col,w in zip(table.columns,widths):col.width=Cm(w)
        pr=table._tbl.tblPr
        borders=OxmlElement('w:tblBorders')
        for side in ['top','left','bottom','right','insideH','insideV']:
            e=OxmlElement('w:'+side);e.set(qn('w:val'),'single');e.set(qn('w:sz'),'4');e.set(qn('w:color'),'D9D9D9');borders.append(e)
        pr.append(borders)
        for i,row in enumerate(table.rows):
            rpr=row._tr.get_or_add_trPr();rpr.append(OxmlElement('w:cantSplit'))
            if i==0:rpr.append(OxmlElement('w:tblHeader'))
            for j,cell in enumerate(row.cells):
                cell.width=Cm(widths[j]);cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
                tcpr=cell._tc.get_or_add_tcPr();marg=OxmlElement('w:tcMar')
                for side in ['top','left','bottom','right']:
                    e=OxmlElement('w:'+side);e.set(qn('w:w'),'90');e.set(qn('w:type'),'dxa');marg.append(e)
                tcpr.append(marg)
                cellb=OxmlElement('w:tcBorders')
                for side in ['top','left','bottom','right']:
                    e=OxmlElement('w:'+side);e.set(qn('w:val'),'single');e.set(qn('w:sz'),'4');e.set(qn('w:color'),'D9D9D9');cellb.append(e)
                tcpr.append(cellb)
                shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'E9EEF3' if i==0 else 'FFFFFF');tcpr.append(shade)
                for p in cell.paragraphs:
                    p.paragraph_format.first_line_indent=Pt(0)
                    p.paragraph_format.keep_with_next=i < len(table.rows)-1
                    p.paragraph_format.line_spacing=1.15
                    p.paragraph_format.space_before=p.paragraph_format.space_after=Pt(2)
                    p.paragraph_format.alignment=WD_ALIGN_PARAGRAPH.CENTER if i==0 else WD_ALIGN_PARAGRAPH.LEFT
                    for run in p.runs:
                        run.font.size=Pt(9.5);run.font.bold=i==0;run.font.color.rgb=RGBColor(0,0,0)
    doc.save(path)

def build_chapter(chapter):
    stem=STEMS[chapter];source=SECTIONS/(stem+'.md');output=SECTIONS/(stem+'.docx')
    subprocess.run(['pandoc',str(source),'--from=markdown+tex_math_dollars','--to=docx','--standalone',
        '--resource-path='+str(SECTIONS),'--output='+str(output)],cwd=ROOT,check=True)
    format_document(output)
    print(output)
    return output

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--chapter',choices=['2','3','all'],default='all')
    args=p.parse_args()
    for chapter in ([2,3] if args.chapter=='all' else [int(args.chapter)]):build_chapter(chapter)
