import io, calendar, os
from datetime import datetime
import pandas as pd
import holidays
from django.shortcuts import render
from django.http import FileResponse
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image, KeepTogether
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER

# Meses em PT-BR, índice 1..12
MESES_PT = [
    "", "JANEIRO", "FEVEREIRO", "MARÇO", "ABRIL", "MAIO", "JUNHO",
    "JULHO", "AGOSTO", "SETEMBRO", "OUTUBRO", "NOVEMBRO", "DEZEMBRO"
]

def _dias_no_mes(ano, mes):
    return calendar.monthrange(ano, mes)[1]

def gerar_escala(ids, dados, ano, mes, restricoes_por_data=None, id_rotina=None):
    """Distribui escala diária com respeito a restrições e um ID fixo em ciclo de 4 dias."""
    num_dias = _dias_no_mes(ano, mes)
    escala = {}
    if not ids and not id_rotina:
        for dia in range(1, num_dias + 1):
            escala[dia] = None
        return escala

    idx = 0
    n = len(ids)

    for dia in range(1, num_dias + 1):
        data_atual = datetime(ano, mes, dia)

        # Se existe um ID em regime fixo de 4 dias
        if id_rotina:
            if (dia - 1) % 4 == 0:
                bloqueado = False
                if restricoes_por_data and id_rotina in restricoes_por_data:
                    for (ini, fim) in restricoes_por_data[id_rotina]:
                        if ini <= data_atual <= fim:
                            bloqueado = True
                            break
                if not bloqueado:
                    escala[dia] = id_rotina
                    continue  # pula o round-robin neste dia

        # Round-robin normal
        if ids:
            tentativas = 0
            alocado = False
            while tentativas < n:
                candidato = ids[idx % n]
                idx += 1
                tentativas += 1

                # Verifica restrições
                bloqueado = False
                if restricoes_por_data and candidato in restricoes_por_data:
                    for (ini, fim) in restricoes_por_data[candidato]:
                        if ini <= data_atual <= fim:
                            bloqueado = True
                            break

                if not bloqueado:
                    escala[dia] = candidato
                    alocado = True
                    break

            if not alocado:
                escala[dia] = None
        else:
            escala[dia] = None

    return escala


def upload_excel(request):
    contexto = {}
    if request.method == "POST" and request.FILES.get("arquivo"):
        try:
            uploaded_file = request.FILES["arquivo"]
            df = pd.read_excel(io.BytesIO(uploaded_file.read()))

            df.columns = [c.strip().lower() for c in df.columns]
            required = ["id", "posto", "nome", "matricula"]
            for col in required:
                if col not in df.columns:
                    contexto["erro"] = f"Planilha precisa ter as colunas: ID, Posto, Nome, Matricula (faltando: {col})"
                    return render(request, "escala/upload_excel.html", contexto)

            dados = {}
            for _, row in df.iterrows():
                try:
                    pid = int(row["id"])
                except Exception:
                    continue
                dados[pid] = {
                    "Posto": str(row["posto"]) if pd.notna(row["posto"]) else "-",
                    "Nome": str(row["nome"]) if pd.notna(row["nome"]) else "-",
                    "Matricula": str(row["matricula"]) if pd.notna(row["matricula"]) else "-",
                }

        except Exception as e:
            contexto["erro"] = f"Erro ao processar o arquivo: {str(e)}"
            return render(request, "escala/upload_excel.html", contexto)

        try:
            mes = int(request.POST.get("mes") or datetime.now().month)
            ano = int(request.POST.get("ano") or datetime.now().year)
        except ValueError:
            mes = datetime.now().month
            ano = datetime.now().year

        excluir_ids = request.POST.getlist("excluir_id[]")
        inicios = request.POST.getlist("inicio[]")
        fins = request.POST.getlist("fim[]")

        excluidos_globais = set()
        restricoes_por_data = {}

        for i in range(max(len(excluir_ids), len(inicios), len(fins))):
            id_val = excluir_ids[i] if i < len(excluir_ids) else ""
            ini_val = inicios[i] if i < len(inicios) else ""
            fim_val = fins[i] if i < len(fins) else ""
            if not id_val:
                continue
            try:
                pid = int(id_val)
            except Exception:
                continue

            if not ini_val or not fim_val:
                excluidos_globais.add(pid)
                continue

            try:
                ini = datetime.strptime(ini_val, "%Y-%m-%d")
                fim = datetime.strptime(fim_val, "%Y-%m-%d")
                if fim < ini:
                    ini, fim = fim, ini
                restricoes_por_data.setdefault(pid, []).append((ini, fim))
            except Exception:
                excluidos_globais.add(pid)

        todos_ids = list(dados.keys())
        ids_ativos = [pid for pid in todos_ids if pid not in excluidos_globais]

        # ID em ciclo fixo
        id_rotina = request.POST.get("id_rotina")
        id_rotina = int(id_rotina) if id_rotina and id_rotina.isdigit() else None
        if id_rotina in ids_ativos:
            ids_ativos.remove(id_rotina)

        # ID que deve ser o primeiro no ciclo normal
        id_primeiro = request.POST.get("id_primeiro")
        id_primeiro = int(id_primeiro) if id_primeiro and id_primeiro.isdigit() else None
        if id_primeiro in ids_ativos:
            # reorganiza a lista: começa do id_primeiro
            pos = ids_ativos.index(id_primeiro)
            ids_ativos = ids_ativos[pos:] + ids_ativos[:pos]

        # Gera escala
        escala = gerar_escala(ids_ativos, dados, ano, mes, restricoes_por_data, id_rotina=id_rotina)

        linhas = []
        for dia, id_ in escala.items():
            if id_ is None or id_ not in dados:
                posto = nome = matricula = "-"
                id_show = "-"
            else:
                pessoa = dados[id_]
                posto = pessoa["Posto"]
                nome = pessoa["Nome"]
                matricula = pessoa["Matricula"]
                id_show = id_
            linhas.append({
                "dia": f"{dia:02d}/{mes:02d}/{ano}",
                "id": id_show,
                "posto": posto,
                "nome": nome,
                "matricula": matricula,
            })

        contexto.update({
            "escala": linhas,
            "mes": mes,
            "ano": ano,
        })

        # Se for PDF
        if "gerar_pdf" in request.POST:
            buffer = io.BytesIO()
            doc = SimpleDocTemplate(
                buffer, pagesize=A4,
                leftMargin=28, rightMargin=28, topMargin=28, bottomMargin=28
            )
            elements = []
            styles = getSampleStyleSheet()

            base_dir = os.path.dirname(os.path.abspath(__file__))
            static_dir = os.path.join(base_dir, "static")
            logo_beic_path = os.path.join(static_dir, "logo_beic.png")

            if os.path.exists(logo_beic_path):
                img = Image(logo_beic_path, width=70, height=70)
                img.hAlign = "CENTER"
                elements.append(img)

            style_center = ParagraphStyle(name="center", alignment=TA_CENTER, fontSize=11, leading=13)
            style_sub = ParagraphStyle(name="sub", alignment=TA_CENTER, fontSize=9, leading=11)
            style_title = ParagraphStyle(name="title", alignment=TA_CENTER, fontSize=11, leading=14)

            elements.append(Paragraph("POLÍCIA MILITAR DA BAHIA", style_center))
            elements.append(Paragraph("PRIMEIRO BATALHÃO DE ENSINO, INSTRUÇÃO E CAPACITAÇÃO", style_sub))

            nome_mes = MESES_PT[mes] if 1 <= mes <= 12 else f"{mes:02d}"
            elements.append(Paragraph(f"<b>ESCALA DE SUPERIOR DE DIA {nome_mes} / {ano}</b>", style_title))
            elements.append(Spacer(1, 10))

            dados_tabela = [["Data", "Posto", "Nome", "Matrícula"]]
            for item in linhas:
                dados_tabela.append([item["dia"], item["posto"], item["nome"], item["matricula"]])

            tabela = Table(dados_tabela, repeatRows=1)
            estilo = TableStyle([
                ("BACKGROUND", (0,0), (-1,0), colors.darkgray),
                ("TEXTCOLOR", (0,0), (-1,0), colors.whitesmoke),
                ("ALIGN", (0,0), (-1,-1), "LEFT"),
                ("GRID", (0,0), (-1,-1), 0.5, colors.black),
                ("FONTSIZE", (0,0), (-1,0), 8.5),
                ("FONTSIZE", (0,1), (-1,-1), 7.5),
                ("BOTTOMPADDING", (0,0), (-1,0), 4),
                ("TOPPADDING", (0,0), (-1,0), 4),
                ("BOTTOMPADDING", (0,1), (-1,-1), 3),
                ("TOPPADDING", (0,1), (-1,-1), 3),
            ])

            feriados = holidays.Brazil(years=[ano])
            for i, item in enumerate(linhas, start=1):
                data_atual = datetime.strptime(item["dia"], "%d/%m/%Y")
                if data_atual.weekday() >= 5 or data_atual in feriados:
                    estilo.add("BACKGROUND", (0,i), (-1,i), colors.lightgrey)

            tabela.setStyle(estilo)
            elements.append(tabela)

            assinatura = KeepTogether([
                Spacer(1, 10),
                Paragraph("EBENÉZER NOEL CARNEIRO DA SILVA TUY- TEN CEL PM", style_center),
                Paragraph("Comandante", style_center),
            ])
            elements.append(assinatura)

            from reportlab.lib.pagesizes import A4 as PAGESIZE
            def draw_signatures(canvas, doc):
                largura, altura = PAGESIZE
                canvas.setFont("Helvetica", 9)

                x1, y1 = 40, altura - 100
                w, h = 200, 60
                canvas.rect(x1, y1, w, h)
                canvas.drawString(x1 + 10, y1 + h - 15, "Visto em:")
                canvas.drawString(x1 + 10, y1 + h - 30, "_____/______/_______")
                canvas.drawString(x1 + 10, y1 + h - 45, "Comandante")

                x2, y2 = largura - 240, 40
                canvas.rect(x2, y2, w, h)
                canvas.drawString(x2 + 10, y2 + h - 15, "Visto em:")
                canvas.drawString(x2 + 10, y2 + h - 30, "_____/______/_______")
                canvas.drawString(x2 + 10, y2 + h - 45, "Subcomandante")

            doc.build(elements, onFirstPage=draw_signatures)

            buffer.seek(0)
            filename = f"escala_{mes:02d}_{ano}.pdf"
            return FileResponse(buffer, as_attachment=True, filename=filename, content_type="application/pdf")

        return render(request, "escala/upload_excel.html", contexto)

    return render(request, "escala/upload_excel.html", contexto)
