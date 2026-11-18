"""Build the A-to-B handoff note using the existing chapter formatting."""
from pathlib import Path
import subprocess
from docx import Document
from build_member_a_chapters import format_document

ROOT=Path(__file__).resolve().parents[1]
source=ROOT/'docs/成员A_工况核对与热源接口说明.md'
out=source.with_suffix('.docx')
subprocess.run(['pandoc',str(source),'--from=markdown+tex_math_dollars','--to=docx','--standalone','--output='+str(out)],check=True)
format_document(out)
doc=Document(out)
for table in doc.tables:
    # Let a long interface table continue naturally, with its repeated header.
    for i,row in enumerate(table.rows):
        for cell in row.cells:
            for p in cell.paragraphs:p.paragraph_format.keep_with_next=(i==0)
doc.save(out)
print(out)
