from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from django.http import Http404, HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

PINE = "263F2A"
SAGE = "E7EDD5"
HEADER = ["Этап", "Вариант", "Ставка, ₽/м²", "Сумма, ₽"]


def details(q):
    return (f'{q["area"]} м²  ·  {q["floor"]}  ·  {q["region"]}  ·  '
            f'Коэффициенты региона и этажности: {q["regional"]:g} и {q["level"]:g}')


def rows(q):
    for row in q["rows"]:
        yield [row["label"],row["choice"] + (" (вручную)" if row["manual"] else ""),
               None if row["manual"] else row["rate"], row["amount"]]


def pdf(out,name,q):
    pdfmetrics.registerFont(TTFont("PortalPT",str(Path(__file__).parent/"fonts/PTSans.ttf")))
    doc = SimpleDocTemplate(out,pagesize=A4,title=name,leftMargin=38,rightMargin=38,topMargin=42,bottomMargin=42)
    def para(value,size=11):
        return Paragraph(escape(value),ParagraphStyle("text",fontName="PortalPT",fontSize=size,
                         leading=size*1.3,textColor=colors.HexColor("#"+PINE)))
    def number(v):
        return format(v,",").replace(","," ") if v is not None else "—"
    data=[HEADER]
    for a,b,c,d in rows(q):
        data.append([para(a),para(b),number(c),number(d)])
    data.append(["Итого","","",number(q["total"])])
    table=Table(data,colWidths=[171,157,79,101],repeatRows=1)
    table.setStyle(TableStyle([
        ("FONTNAME",(0,0),(-1,-1),"PortalPT"),("FONTSIZE",(0,0),(-1,-1),11),
        ("BACKGROUND",(0,0),(-1,0),colors.HexColor("#"+PINE)),("TEXTCOLOR",(0,0),(-1,0),colors.white),
        ("BACKGROUND",(0,-1),(-1,-1),colors.HexColor("#"+SAGE)),("ALIGN",(2,0),(-1,-1),"RIGHT"),
        ("VALIGN",(0,0),(-1,-1),"MIDDLE"),("TOPPADDING",(0,0),(-1,-1),8),
        ("BOTTOMPADDING",(0,0),(-1,-1),8),("LINEBELOW",(0,1),(-1,-2),.4,colors.lightgrey),
    ]))
    doc.build([para("ГОРОД ПОЗАДИ   /   СМЕТА",11),Spacer(1,18),para(name,23),Spacer(1,8),
               para(details(q)),Spacer(1,18),table,Spacer(1,16),
               para(f'{number(q["total"])} ₽   ·   {number(q["unit"])} ₽/м²',18),
               Spacer(1,10),para(q["note"])])


def excel(out,name,q):
    book=Workbook()
    sheet=book.active
    sheet.title="Смета"
    sheet.sheet_view.showGridLines=False
    sheet.freeze_panes="A6"
    for col,width in zip("ABCD",(36,34,20,22)):
        sheet.column_dimensions[col].width=width
    for i,value in enumerate(["Город позади · Смета",name,details(q),q["note"]],1):
        sheet.merge_cells(start_row=i,end_row=i,start_column=1,end_column=4)
        cell=sheet.cell(i,1,value)
        cell.data_type="s"
        cell.font=Font(bold=i<3,size=15 if i==2 else 11,color=PINE)
        cell.alignment=Alignment(wrap_text=True,vertical="center")
        sheet.row_dimensions[i].height=50 if i in (2,4) else 26
    sheet.append(HEADER)
    for row in rows(q):
        sheet.append(row)
    end=sheet.max_row
    sheet.append(["Итого, ₽",None,None,f"=SUM(D6:D{end})"])
    sheet.append(["За м², ₽",None,None,f'=ROUND(D{end+1}/{q["area"]},0)'])
    for line in sheet.iter_rows(min_row=5):
        i=line[0].row
        sheet.row_dimensions[i].height=54 if 5<i<=end else 28
        for cell in line:
            if i<=end and isinstance(cell.value,str):
                cell.data_type="s"
            cell.fill=PatternFill("solid",fgColor=PINE if i==5 else SAGE if i>end else ("F7F8EF" if i%2==0 else "FFFFFF"))
            cell.font=Font(bold=i==5 or i>end,color="FFFFFF" if i==5 else PINE)
            cell.alignment=Alignment(wrap_text=True,vertical="center")
            if cell.column>=3:
                cell.number_format='#,##0'
    book.save(out)


def export(fmt,name,quote):
    output=BytesIO()
    if fmt=="pdf":
        pdf(output,name,quote)
        mime="application/pdf"
    elif fmt=="xlsx":
        excel(output,name,quote)
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        raise Http404
    result=HttpResponse(output.getvalue(),content_type=mime)
    result["Content-Disposition"]=f'attachment; filename="gorod-pozadi.{fmt}"'
    result["Cache-Control"]="private, no-store"
    return result
