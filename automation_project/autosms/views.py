import os
import re
import math
import io
import requests
import pandas as pd

from django.conf              import settings
from django.shortcuts         import render
from django.http              import HttpResponse
from django.core.files.storage import FileSystemStorage

from .forms  import SMSCampaignForm
from .models import Campaign, SMSLog

# ─── Configuração da API HTTP Integration (1.1) ─────────────────────────
ACCOUNT = getattr(settings, 'SONAVOIP_ACCOUNT', os.getenv('SONAVOIP_ACCOUNT'))
CODE    = getattr(settings, 'SONAVOIP_CODE',    os.getenv('SONAVOIP_CODE'))
API_URL = getattr(settings, 'SONAVOIP_API_URL',
                  'https://api-sms.sonavoip.com.br/integracao.do')
if not ACCOUNT or not CODE:
    raise RuntimeError("Configure SONAVOIP_ACCOUNT e SONAVOIP_CODE no settings ou no .env")

# Regex para [PLACEHOLDER] e para extrair o código de dentro de <td>…</td>
PLACEHOLDER_RE    = re.compile(r'\[([^\]]+)\]')
RESPONSE_CODE_RE  = re.compile(r'<td>\s*(\d+)\s*</td>')


def apply_template(template: str, row: dict) -> str:
    def repl(m):
        key = m.group(1).strip().lower()
        return str(row.get(key, ''))
    return PLACEHOLDER_RE.sub(repl, template)


def sms_view(request):
    if request.method == 'POST':
        # etapa de filtragem por carteiras
        if 'selected_carteiras' in request.POST:
            # recuperar dados do form e arquivo
            fname       = request.POST['excel_filename']
            method      = request.POST['method']
            camp_name   = request.POST['campaign_name']
            cost_center = request.POST['cost_center']
            description = request.POST['description']
            tpl         = request.POST['message']
            selected    = request.POST.getlist('selected_carteiras')

            fs   = FileSystemStorage()
            path = fs.path(fname)

            # 1) ler e filtrar DataFrame
            df = pd.read_excel(path, sheet_name='Operador', engine='openpyxl', dtype=str)
            df.columns = df.columns.str.strip().str.lower()
            # status negativo
            neg = pd.read_excel(os.path.join(settings.BASE_DIR, 'dados', 'Status - Negativo.xlsx'), engine='openpyxl', dtype=str)
            neg.columns = neg.columns.str.strip().str.lower()
            df = df[~df['status'].isin(neg['status'].str.strip())]
            # apto/normal
            if method == 'apto':
                stat = pd.read_excel(os.path.join(settings.BASE_DIR, 'dados', 'Status.xlsx'), engine='openpyxl', dtype=str)
                stat.columns = stat.columns.str.strip().str.lower()
                df = df[df['status virtua'].isin(stat['cod. evento'].str.strip())]
            else:
                df = df[df['multicanalidades'].str.contains('sms', case=False, na=False)]
            # filtrar carteiras selecionadas
            df = df[df['carteira'].isin(selected)]

            # manter coluna 'loteamento/curso/luc' como 'emp'
            df['emp'] = df.get('loteamento/curso/luc', '')

            # merge telefones e normaliza DDI
            tel = pd.read_excel(os.path.join(settings.BASE_DIR, 'dados', 'telefone-preferencial-geral.xlsx'), engine='openpyxl', dtype=str)
            tel.columns = tel.columns.str.strip().str.lower()
            tel_col = next(c for c in ('tel1','tel2','tel3') if c in tel.columns)
            df = df.merge(tel[['cpf/cnpj', tel_col]], on='cpf/cnpj', how='inner')
            df[tel_col] = df[tel_col].apply(lambda p: f"55{p.strip()}" if pd.notna(p) and not str(p).startswith('55') else p)

            # 2) criar campanha
            campaign = Campaign.objects.create(
                name=camp_name,
                message_template=tpl,
                cost_center=cost_center,
                description=description
            )

            # 3) disparo e coleta de resultados
            results = []
            for idx, row in df.iterrows():
                data   = row.to_dict()
                numero = data[tel_col]
                text   = apply_template(tpl, data)
                payload = {
                    "account": ACCOUNT,
                    "code": CODE,
                    "type": "E",
                    "dispatch": "send",
                    "msg": text,
                    "to": numero,
                    "id": f"{description}-{idx}",
                    "tipoEnvio": "2",
                    "client": cost_center,
                    "schedule": ""
                }
                api_code, resp_txt = 0, ''
                try:
                    resp = requests.post(API_URL, data=payload, timeout=30)
                    resp.raise_for_status()
                    html = resp.text
                    m = RESPONSE_CODE_RE.search(html)
                    api_code = int(m.group(1)) if m else resp.status_code
                    resp_txt = html
                except Exception as e:
                    resp_txt = str(e)

                # log no banco
                clean = {k: (None if isinstance(v,float) and math.isnan(v) else v) for k,v in data.items()}
                SMSLog.objects.create(
                    campaign=campaign,
                    phone=numero,
                    recipient_data=clean,
                    message=text,
                    status_code=api_code,
                    response_text=resp_txt
                )
                # coletar para planilha
                results.append({
                    'Telefone': numero,
                    'EMP': data.get('emp',''),
                    'Nome': data.get('nome',''),
                    'CPF/CNPJ': data.get('cpf/cnpj',''),
                    'Mensagem': text,
                    'Status': api_code
                })

            # 4) gerar planilha de saída
            out_df = pd.DataFrame(results)
            out_df = out_df[['Telefone','EMP','Nome','CPF/CNPJ','Mensagem','Status']]
            output = io.BytesIO()
            with pd.ExcelWriter(output, engine='openpyxl') as writer:
                out_df.to_excel(writer, index=False, sheet_name='Enviados')
            output.seek(0)

            # remover arquivo temporário
            fs.delete(fname)

            # resposta com download
            resp = HttpResponse(
                output.read(),
                content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            )
            resp['Content-Disposition'] = f'attachment; filename="envio_{campaign.id}.xlsx"'
            return resp

        # etapa inicial: upload + escolha de carteiras
        form = SMSCampaignForm(request.POST, request.FILES)
        if not form.is_valid():
            return render(request, 'autosms/sms.html', {'form': form})
        fs    = FileSystemStorage()
        xfile = form.cleaned_data['excel_file']
        fname = fs.save(xfile.name, xfile)
        path  = fs.path(fname)
        df    = pd.read_excel(path, sheet_name='Operador', engine='openpyxl', dtype=str)
        df.columns = df.columns.str.strip().str.lower()
        unique = df['carteira'].dropna().unique().tolist()
        if len(unique) > 1:
            return render(request, 'autosms/choose_carteiras.html', {
                'unique_carteiras': unique,
                'excel_filename': fname,
                'method': form.cleaned_data['method'],
                'campaign_name': form.cleaned_data['campaign_name'],
                'cost_center': form.cleaned_data['cost_center'],
                'description': form.cleaned_data['description'],
                'message': form.cleaned_data['message'],
            })
        # se só uma carteira, prossegue automático
        request.POST = request.POST.copy()
        request.POST['selected_carteiras'] = unique[0]
        request.POST['excel_filename'] = fname
        return sms_view(request)

    # GET → exibe formulário
    return render(request, 'autosms/sms.html', {'form': SMSCampaignForm()})
