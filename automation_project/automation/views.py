import os
import io
import zipfile
import pandas as pd
from django.shortcuts import render
from django.http import HttpResponse
from django.core.files.storage import FileSystemStorage
from django.conf import settings

# Caminho para o arquivo telefone-preferencial.xlsx na pasta "dados"
TELEFONE_PREFERENCIAL_PATH = os.path.join(settings.BASE_DIR, 'dados', 'telefone-preferencial.xlsx')

def process_file(request):
    if request.method == 'POST' and request.FILES.get('excel_file'):
        excel_file = request.FILES['excel_file']
        fs = FileSystemStorage()
        # Salva o arquivo enviado temporariamente
        filename = fs.save(excel_file.name, excel_file)
        uploaded_file_path = fs.path(filename)
        
        try:
            # Lê a aba "Operador" do arquivo Excel enviado
            df_operador = pd.read_excel(uploaded_file_path, sheet_name='Operador')
        except Exception as e:
            return HttpResponse("Erro ao ler o arquivo Excel: " + str(e))
        
        # Normaliza os nomes das colunas (remove espaços e converte para minúsculas)
        df_operador.columns = df_operador.columns.str.strip().str.lower()
        print("Colunas do Operador:", df_operador.columns.tolist())
        
        if 'multicanalidades' not in df_operador.columns:
            return HttpResponse("A coluna 'multicanalidades' não foi encontrada na planilha 'Operador'.")
        
        # Filtra as linhas onde a coluna "multicanalidades" contenha "automatico"
        filtro = df_operador['multicanalidades'].str.contains('automatico', case=False, na=False)
        df_filtrado = df_operador[filtro]
        
        try:
            # Lê o arquivo Excel com os dados de telefone
            df_telefone = pd.read_excel(TELEFONE_PREFERENCIAL_PATH, engine='openpyxl', dtype=str)
        except Exception as e:
            return HttpResponse("Erro ao ler o arquivo telefone-preferencial.xlsx: " + str(e))
        
        # Normaliza os nomes das colunas do arquivo de telefone
        df_telefone.columns = df_telefone.columns.str.strip().str.lower()
        print("Colunas do Telefone:", df_telefone.columns.tolist())
        
        # Considera as colunas de telefone (tel1, tel2, tel3) se existirem
        telefone_cols = [col for col in ['tel1', 'tel2', 'tel3'] if col in df_telefone.columns]
        
        # Remove a coluna "nome" do arquivo de telefone (usaremos a do Operador)
        if 'nome' in df_telefone.columns:
            df_telefone.drop(columns=['nome'], inplace=True)
        
        # Verifica se a coluna 'cpf/cnpj' existe em ambos os DataFrames
        if 'cpf/cnpj' not in df_filtrado.columns or 'cpf/cnpj' not in df_telefone.columns:
            return HttpResponse("A coluna 'cpf/cnpj' não foi encontrada em um dos arquivos.")
        
        # Converte a coluna 'cpf/cnpj' para string em ambos os DataFrames
        df_filtrado.loc[:, 'cpf/cnpj'] = df_filtrado['cpf/cnpj'].astype(str)
        df_telefone.loc[:, 'cpf/cnpj'] = df_telefone['cpf/cnpj'].astype(str)
        
        # Definindo as colunas desejadas para o resultado
        colunas_resultado = ['nome', 'cpf/cnpj'] + telefone_cols

        # Função auxiliar para processar e gerar CSV a partir de um DataFrame filtrado
        def gerar_csv(df):
            # Verifica se todas as colunas desejadas existem no DataFrame mesclado
            for col in colunas_resultado:
                if col not in df.columns:
                    raise ValueError(f"A coluna '{col}' não foi encontrada no resultado da mesclagem.")
            df_resultado = df[colunas_resultado]
            resultado_csv = df_resultado.to_csv(
                index=False,
                header=False,
                sep=';',
                encoding='utf-8-sig'
            )
            return resultado_csv

        # Se existir a coluna "carteira", separe os dados por cada carteira
        if 'carteira' in df_filtrado.columns:
            # Obtém os valores distintos da coluna "carteira" na filtragem
            carteiras = df_filtrado['carteira'].unique()
            
            # Se houver somente 1 carteira, podemos seguir o fluxo normal
            if len(carteiras) == 1:
                try:
                    # Realiza o merge com base na coluna 'cpf/cnpj'
                    df_merged = pd.merge(df_filtrado, df_telefone, on='cpf/cnpj', how='inner')
                except Exception as e:
                    return HttpResponse("Erro ao mesclar os DataFrames: " + str(e))
                
                try:
                    resultado_csv = gerar_csv(df_merged)
                except ValueError as ve:
                    return HttpResponse(str(ve))
                
                response = HttpResponse(resultado_csv, content_type='text/csv')
                response['Content-Disposition'] = 'attachment; filename="Resultado.csv"'
            else:
                # Se houver mais de uma carteira, gera um CSV para cada uma e compacta em um ZIP
                in_memory = io.BytesIO()
                with zipfile.ZipFile(in_memory, mode='w') as zf:
                    for carteira in carteiras:
                        df_por_carteira = df_filtrado[df_filtrado['carteira'] == carteira]
                        try:
                            df_merged = pd.merge(df_por_carteira, df_telefone, on='cpf/cnpj', how='inner')
                            resultado_csv = gerar_csv(df_merged)
                        except Exception as e:
                            return HttpResponse("Erro ao processar a carteira " + carteira + ": " + str(e))
                        # Define um nome de arquivo para cada carteira (remova espaços se necessário)
                        nome_arquivo = f"Resultado_{carteira.replace(' ', '_')}.csv"
                        zf.writestr(nome_arquivo, resultado_csv)
                in_memory.seek(0)
                response = HttpResponse(in_memory, content_type='application/zip')
                response['Content-Disposition'] = 'attachment; filename="Resultados.zip"'
        else:
            # Se não existir a coluna "carteira", processa normalmente
            try:
                df_merged = pd.merge(df_filtrado, df_telefone, on='cpf/cnpj', how='inner')
            except Exception as e:
                return HttpResponse("Erro ao mesclar os DataFrames: " + str(e))
            
            try:
                resultado_csv = gerar_csv(df_merged)
            except ValueError as ve:
                return HttpResponse(str(ve))
            
            response = HttpResponse(resultado_csv, content_type='text/csv')
            response['Content-Disposition'] = 'attachment; filename="Resultado.csv"'
        
        # Remove o arquivo temporário enviado
        fs.delete(filename)
        return response

    return render(request, 'automation/upload.html')
