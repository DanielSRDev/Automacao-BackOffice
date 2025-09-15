import os
import io
import zipfile
import pandas as pd
from io import BytesIO
from django.shortcuts import render
from django.http import HttpResponse
from django.core.files.storage import FileSystemStorage
from django.conf import settings
import xlsxwriter

# Caminho para o arquivo de telefones
TELEFONE_PREFERENCIAL_PATH = os.path.join(settings.BASE_DIR, 'dados', 'telefone-preferencial-geral.xlsx')

def process_file_zap(request):
    if request.method == 'POST' and request.FILES.get('excel_file'):
        excel_file = request.FILES['excel_file']
        fs = FileSystemStorage()
        # Salva o arquivo enviado temporariamente
        filename = fs.save(excel_file.name, excel_file)
        uploaded_file_path = fs.path(filename)

        # Lê a aba "Operador" do arquivo enviado
        try:
            df_operador = pd.read_excel(uploaded_file_path, sheet_name='Operador')
        except Exception as e:
            return HttpResponse("Erro ao ler o arquivo Excel: " + str(e))
        
        # Normaliza os nomes das colunas: remove espaços e converte para minúsculas
        df_operador.columns = df_operador.columns.str.strip().str.lower()

        if 'multicanalidades' not in df_operador.columns:
            return HttpResponse("A coluna 'multicanalidades' não foi encontrada na planilha 'Operador'.")

        # Filtra as linhas cujo conteúdo na coluna 'multicanalidades' contenha "whatsapp"
        filtro = df_operador['multicanalidades'].str.contains('whatsapp', case=False, na=False)
        df_filtrado = df_operador[filtro]

        # Lê o arquivo Excel com dados de telefone
        try:
            df_telefone = pd.read_excel(TELEFONE_PREFERENCIAL_PATH, engine='openpyxl', dtype=str)
        except Exception as e:
            return HttpResponse("Erro ao ler o arquivo telefone-preferencial-geral.xlsx: " + str(e))
        
        df_telefone.columns = df_telefone.columns.str.strip().str.lower()

        # Seleciona apenas UMA coluna de telefone (tel1, tel2 ou tel3)
        telefone_col = None
        for col in ['tel1', 'tel2', 'tel3']:
            if col in df_telefone.columns:
                telefone_col = col
                break
        if telefone_col is None:
            return HttpResponse("Nenhuma coluna de telefone (tel1, tel2 ou tel3) encontrada em telefone-preferencial-geral.xlsx.")
        
        # Remove a coluna "nome" (se existir) do df_telefone, pois usaremos a do operador
        if 'nome' in df_telefone.columns:
            df_telefone.drop(columns=['nome'], inplace=True)

        # Verifica a existência da coluna 'cpf/cnpj' em ambos DataFrames
        if 'cpf/cnpj' not in df_filtrado.columns or 'cpf/cnpj' not in df_telefone.columns:
            return HttpResponse("A coluna 'CPF/CNPJ' não foi encontrada em um dos arquivos.")
        
        # Converte a coluna 'cpf/cnpj' para string
        df_filtrado['cpf/cnpj'] = df_filtrado['cpf/cnpj'].astype(str)
        df_telefone['cpf/cnpj'] = df_telefone['cpf/cnpj'].astype(str)

        # Função para garantir que o telefone inicie com "55"
        def add_country_code(phone):
            if pd.isna(phone):
                return phone
            phone = str(phone).strip()
            if not phone.startswith("55"):
                return "55" + phone
            return phone

        # Função auxiliar para processar um DataFrame e gerar o XLSX em memória
        def gerar_xlsx(df_merged):
            # Checa se as colunas necessárias existem no resultado da mesclagem
            for col in ['nome', 'cpf/cnpj', telefone_col]:
                if col not in df_merged.columns:
                    raise ValueError(f"A coluna '{col}' não foi encontrada no resultado da mesclagem.")
            
            # Aplica a função para adicionar o código do país
            df_merged[telefone_col] = df_merged[telefone_col].apply(add_country_code)
            
            # Renomeia as colunas conforme o padrão desejado
            df_merged.rename(columns={
                telefone_col: "Mobile Number * (with country code)",
                'nome': "Name",
                'cpf/cnpj': "CPF/CNPJ"
            }, inplace=True)
            
            # Cria o DataFrame final com apenas as colunas desejadas
            df_final = df_merged[["Mobile Number * (with country code)", "Name", "CPF/CNPJ"]]
            
            # Exporta o DataFrame para XLSX em memória
            output = BytesIO()
            with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
                df_final.to_excel(writer, index=False, sheet_name='Resultado')
            return output.getvalue()

        # Verifica se existe a coluna "carteira" para separar os arquivos por carteira
        if 'carteira' in df_filtrado.columns:
            carteiras = df_filtrado['carteira'].unique()
            
            # Se apenas uma carteira, processa normalmente
            if len(carteiras) == 1:
                try:
                    df_merged = pd.merge(df_filtrado, df_telefone[['cpf/cnpj', telefone_col]], on='cpf/cnpj', how='inner')
                    xlsx_data = gerar_xlsx(df_merged)
                except Exception as e:
                    return HttpResponse("Erro ao processar os dados: " + str(e))
                response = HttpResponse(
                    xlsx_data,
                    content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                )
                response['Content-Disposition'] = 'attachment; filename="Resultado.xlsx"'
            else:
                # Caso haja mais de uma carteira, gera um XLSX para cada uma e compacta em um ZIP
                in_memory_zip = io.BytesIO()
                with zipfile.ZipFile(in_memory_zip, mode='w') as zf:
                    for carteira in carteiras:
                        df_por_carteira = df_filtrado[df_filtrado['carteira'] == carteira]
                        try:
                            df_merged = pd.merge(df_por_carteira, df_telefone[['cpf/cnpj', telefone_col]], on='cpf/cnpj', how='inner')
                            xlsx_data = gerar_xlsx(df_merged)
                        except Exception as e:
                            return HttpResponse("Erro ao processar a carteira " + carteira + ": " + str(e))
                        # Define um nome para o arquivo XLSX, removendo espaços
                        nome_arquivo = f"Resultado_{carteira.replace(' ', '_')}.xlsx"
                        zf.writestr(nome_arquivo, xlsx_data)
                in_memory_zip.seek(0)
                response = HttpResponse(in_memory_zip, content_type='application/zip')
                response['Content-Disposition'] = 'attachment; filename="Resultados.zip"'
        else:
            # Se não houver a coluna "carteira", processa normalmente
            try:
                df_merged = pd.merge(df_filtrado, df_telefone[['cpf/cnpj', telefone_col]], on='cpf/cnpj', how='inner')
                xlsx_data = gerar_xlsx(df_merged)
            except Exception as e:
                return HttpResponse("Erro ao processar os dados: " + str(e))
            response = HttpResponse(
                xlsx_data,
                content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            )
            response['Content-Disposition'] = 'attachment; filename="Resultado.xlsx"'

        # Remove o arquivo temporário enviado
        fs.delete(filename)
        return response

    # Renderiza um template com o formulário de upload, por exemplo, zap.html
    return render(request, 'automationzap/zap.html')
