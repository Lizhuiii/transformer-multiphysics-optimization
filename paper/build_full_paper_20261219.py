"""Build the integrated course manuscript from its committed Markdown source.
Requires Pandoc, python-docx, matplotlib and numpy. Run from repository root.
The generated DOCX has editable equations and a static linked chapter TOC.
To populate page numbers, run again with --page-map <JSON> from the PDF audit.
"""
from pathlib import Path
from copy import deepcopy
import argparse,re,json,subprocess
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch,FancyArrowPatch
from docx import Document
from docx.shared import Cm,Pt,RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
ROOT=Path(__file__).resolve().parents[1]; P=ROOT/'paper'
STEM='变压器电磁热建模与多目标优化_完整统稿_20261219'
def el(tag,**attrs):
 e=OxmlElement(tag)
 for k,v in attrs.items():e.set(qn(k),str(v))
 return e
def make_route():
 from matplotlib import font_manager
 fp=subprocess.check_output(['fc-match','-f','%{file}','Noto Sans CJK SC'],text=True).strip();font_manager.fontManager.addfont(fp)
 plt.rcParams['font.family']=[font_manager.FontProperties(fname=fp).get_name(),'DejaVu Sans'];plt.rcParams['axes.unicode_minus']=False
 fig,ax=plt.subplots(figsize=(11.8,4.2));fig.patch.set_facecolor('white');ax.set(xlim=(-.2,11.8),ylim=(-.2,4));ax.axis('off')
 xs=[0,3,6,9];y1,y2=2.35,.35;w,h=2.55,1.1
 labels=['参数范围与LHS采样\n120组设计，6组开发','电磁有限元\n50 Hz，50 RMS安匝','损耗与热源映射\n总损耗、端部功率分列','二维稳态热场\n有限体积，功率平衡', '15点数值回代\n误差与非支配关系核对','NSGA-II结构搜索\n固定h=10，四个变量','两类MLP代理对照\n解析特征与软约束','114组成对数据\n按结构分组80/17/17']
 for i,t in enumerate(labels):
  x=xs[i%4];y=y1 if i<4 else y2
  ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=.08,rounding_size=.08',linewidth=1,edgecolor='#516779',facecolor='#EFF3F6'))
  ax.text(x+w/2,y+h/2,t,ha='center',va='center',fontsize=10.5,color='#172F41',linespacing=1.7)
 for i in range(3):
  ax.add_patch(FancyArrowPatch((xs[i]+w+.08,y1+h/2),(xs[i+1]-.08,y1+h/2),arrowstyle='-|>',mutation_scale=13,color='#516779'))
  ax.add_patch(FancyArrowPatch((xs[i+1]-.08,y2+h/2),(xs[i]+w+.08,y2+h/2),arrowstyle='-|>',mutation_scale=13,color='#516779'))
 ax.add_patch(FancyArrowPatch((xs[3]+w/2,y1-.1),(xs[3]+w/2,y2+h+.1),arrowstyle='-|>',mutation_scale=13,color='#516779'))
 fig.savefig(ROOT/'figures/fig_01_01_full_pipeline_20261219.png',dpi=220,bbox_inches='tight');plt.close(fig)
def make_s001_mesh():
 import csv
 rows=list(csv.DictReader((ROOT/'results/thermal_core_copper_model_estimate_v1/S001/mesh_and_energy.csv').open()))
 x=[float(v['max_step_mm']) for v in rows];y=[float(v['max_rise_K']) for v in rows]
 fig,ax=plt.subplots(figsize=(7.2,4.2))
 ax.plot(x,y,'o-',color='#24577B',linewidth=1.7,markersize=6)
 ax.set(xlabel='最大网格步长 / mm',ylabel='最高条件温升 / K',xticks=[8,4,2],xlim=(8.7,1.3),ylim=(51.688,51.758))
 for a,c in zip(x,y):ax.annotate(f'{c:.6f} K',(a,c),xytext=(0,11),textcoords='offset points',ha='center',fontsize=10)
 ax.set_title('S001：铁损 + 有效段铜损',fontsize=12,pad=14)
 ax.text(.5,-.24,'二维加载功率 Q = 92.109526 W；原始归档数据，未重新求解',ha='center',transform=ax.transAxes,fontsize=9)
 ax.grid(alpha=.22);fig.subplots_adjust(left=.14,right=.96,top=.86,bottom=.25)
 fig.savefig(ROOT/'figures/fig_05_01_s001_core_copper_mesh_20261219.png',dpi=220);plt.close(fig)

def font(st,size=11,bold=False,east='Noto Serif CJK SC'):
 st.font.name='Times New Roman';st.font.size=Pt(size);st.font.bold=bold;st.font.color.rgb=RGBColor(0,0,0)
 rp=st.element.get_or_add_rPr();rf=rp.get_or_add_rFonts();rf.set(qn('w:eastAsia'),east)
 for k in ('asciiTheme','hAnsiTheme','eastAsiaTheme','cstheme'):
  if qn('w:'+k) in rf.attrib:del rf.attrib[qn('w:'+k)]
def getstyle(d,n):return next(s for s in d.styles if s.name==n or s.style_id==n.replace(' ',''))
def bookmark(p,name,num):
 p._p.insert(0,el('w:bookmarkStart',**{'w:id':num,'w:name':name}));p._p.append(el('w:bookmarkEnd',**{'w:id':num}))
def main(page_map=None):
 make_route();make_s001_mesh();src=P/(STEM+'.md');raw=P/(STEM+'.raw.docx');out=P/(STEM+'.docx')
 subprocess.run(['pandoc',str(src),'--from=markdown+tex_math_dollars','--to=docx','--standalone','--resource-path='+str(P),'-o',str(raw)],cwd=ROOT,check=True)
 d=Document(raw)
 for s in d.sections:
  s.page_width=Cm(21);s.page_height=Cm(29.7);s.left_margin=s.right_margin=Cm(2.25);s.top_margin=s.bottom_margin=Cm(2.1)
  s.different_first_page_header_footer=True
  fp=s.footer.paragraphs[0];fp.alignment=WD_ALIGN_PARAGRAPH.CENTER;fp._p.append(el('w:fldSimple',**{'w:instr':'PAGE'}))
 for n in ['Normal','Body Text','First Paragraph','Compact','Caption','Image Caption','Table Caption','Bibliography']:
  try:st=getstyle(d,n)
  except StopIteration:continue
  font(st,10.5 if n not in ['Caption','Image Caption','Table Caption','Bibliography'] else 9)
  st.paragraph_format.line_spacing=1.2;st.paragraph_format.space_after=Pt(4)
 for n,size in [('Title',19),('Heading 1',16),('Heading 2',12.5),('Heading 3',11.5)]:
  st=getstyle(d,n);font(st,size,True,'Noto Sans CJK SC');st.paragraph_format.keep_with_next=True;st.paragraph_format.space_before=Pt(12);st.paragraph_format.space_after=Pt(7)
  if n=='Title':
   for bd in st.element.xpath('./w:pPr/w:pBdr'):bd.getparent().remove(bd)
 for p in d.paragraphs:
  name=p.style.name
  if name=='Heading 1':
   p.paragraph_format.page_break_before=True;p.paragraph_format.alignment=WD_ALIGN_PARAGRAPH.CENTER
  elif name in ['Body Text','First Paragraph','Normal']:
   p.paragraph_format.alignment=WD_ALIGN_PARAGRAPH.JUSTIFY
   p.paragraph_format.first_line_indent=Pt(21) if p.text and not p.text.startswith(('表','图','[','关键词','Keywords')) else Pt(0)
  if p.text.startswith(('表','图')) and name not in ('Heading 1','Heading 2'):
   p.paragraph_format.first_line_indent=Pt(0)
  if p.text.startswith('表') and len(p.text)<90:
   p.paragraph_format.keep_with_next=True;p.alignment=WD_ALIGN_PARAGRAPH.CENTER
  if name in ['Caption','Image Caption','Table Caption']:
   p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.first_line_indent=Pt(0)
   for r in p.runs:r.font.italic=False
  if p._p.xpath('.//w:drawing'):
   p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.keep_with_next=True;p.paragraph_format.first_line_indent=Pt(0)
  if p._p.xpath('.//m:oMathPara'):
   p.paragraph_format.first_line_indent=Pt(0);p.paragraph_format.space_before=Pt(5);p.paragraph_format.space_after=Pt(6)
  if p.text.startswith('['):
   p.paragraph_format.first_line_indent=Pt(0);p.paragraph_format.space_after=Pt(6);p.paragraph_format.line_spacing=1.15
   for r in p.runs:r.font.size=Pt(9)
  for r in p.runs:
   r.font.color.rgb=RGBColor(0,0,0)
   if r.style and r.style.name=='Verbatim Char':r.font.name='Times New Roman';r.font.size=Pt(9)
 for ti,table in enumerate(d.tables):
  table.alignment=WD_TABLE_ALIGNMENT.CENTER;table.autofit=False;n=len(table.columns)
  if n==3:widths=[3.2,4.5,8.8]
  elif n==4:widths=[3.3,4.4,4.4,4.4]
  elif n==5:widths=[5.4,2.6,2.7,2.9,2.9]
  elif n==6:widths=[2.2,2.3,2.7,3,3.2,3.1]
  elif n==7:
   # Metric, representative design, and back-substitution tables have different text needs.
   txt=table.cell(0,0).text
   if txt=='模型':widths=[3.3,2.1,3.1,1.9,1.9,2.1,2.1]
   else:widths=[2.4,2.35,2.35,2.35,2.35,2.35,2.35]
  else:widths=[16.5/n]*n
  for c,w in zip(table.columns,widths):c.width=Cm(w)
  borders=el('w:tblBorders')
  for side in ['top','left','bottom','right','insideH','insideV']:borders.append(el('w:'+side,**{'w:val':'single','w:sz':'4','w:color':'D2D7DC'}))
  table._tbl.tblPr.append(borders)
  for i,row in enumerate(table.rows):
   pr=row._tr.get_or_add_trPr();pr.append(el('w:cantSplit'))
   if i==0:pr.append(el('w:tblHeader'))
   for j,cell in enumerate(row.cells):
    cell.width=Cm(widths[j]);cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
    mar=el('w:tcMar')
    for side in ['top','bottom','left','right']:mar.append(el('w:'+side,**{'w:w':'65','w:type':'dxa'}))
    cell._tc.get_or_add_tcPr().append(mar)
    if i==0:cell._tc.get_or_add_tcPr().append(el('w:shd',**{'w:fill':'EDF0F3'}))
    for p in cell.paragraphs:
     p.paragraph_format.keep_with_next=(i==0);p.paragraph_format.first_line_indent=Pt(0);p.paragraph_format.space_before=Pt(2);p.paragraph_format.space_after=Pt(2);p.paragraph_format.line_spacing=1.1
     p.alignment=WD_ALIGN_PARAGRAPH.CENTER if i==0 else WD_ALIGN_PARAGRAPH.LEFT
     for r in p.runs:r.font.size=Pt(8.6 if n>=6 else 9);r.font.bold=(i==0);r.font.color.rgb=RGBColor(0,0,0)
 # Prepend cover using its own full-page paragraph sequence.
 first=d.paragraphs[0]._p
 cover=[('微分方程课程论文',16,False),('数据—物理双驱动的变压器\n电磁—热建模与多目标优化',22,True),('单向二维模型、代理学习与数值回代',12,False),('成员A：江玉婷\n成员B：孙宜瑶\n成员C：赖钰',13,False),('2026年12月',12,False)]
 for i,(txt,size,bold) in enumerate(cover):
  p=d.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.space_before=Pt(70 if i==0 else 30);p.paragraph_format.space_after=Pt(12)
  r=p.add_run(txt);r.font.name='Times New Roman';r.font.size=Pt(size);r.font.bold=bold;r.font.color.rgb=RGBColor(0,0,0);r._r.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'),'Noto Sans CJK SC' if bold else 'Noto Serif CJK SC')
  first.addprevious(p._p)
 # Native heading bookmarks and a deterministic chapter TOC before chapter 1.
 headings=[p for p in d.paragraphs if p.style.name=='Heading 1']; target=next(p for p in headings if p.text.startswith('第1章'))
 for i,p in enumerate(headings):bookmark(p,'sec_'+str(i),100+i)
 toc=d.add_paragraph('目录',style=getstyle(d,'Heading 1'));toc.paragraph_format.page_break_before=True;toc.alignment=WD_ALIGN_PARAGRAPH.CENTER;target._p.addprevious(toc._p)
 for i,p in enumerate(headings):
  row=d.add_paragraph();row.paragraph_format.space_after=Pt(9);row.paragraph_format.first_line_indent=Pt(0);row.paragraph_format.tab_stops.add_tab_stop(Cm(15.5),WD_ALIGN_PARAGRAPH.RIGHT)
  link=el('w:hyperlink',**{'w:anchor':'sec_'+str(i)});r=el('w:r');r.append(el('w:rPr'));t=el('w:t');t.text=p.text;r.append(t);link.append(r);row._p.append(link)
  val=str((page_map or {}).get(p.text,'—'));row.add_run('\t'+val);target._p.addprevious(row._p)
 d.core_properties.title='数据—物理双驱动的变压器电磁—热建模与多目标优化';d.core_properties.author='江玉婷；孙宜瑶；赖钰';d.core_properties.subject='微分方程课程论文'
 d.save(out);raw.unlink();print(out)
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('--page-map',type=Path);a=ap.parse_args();main(json.loads(a.page_map.read_text()) if a.page_map else None)
