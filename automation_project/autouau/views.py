from django.shortcuts import render
import pandas as pd
from django.http import HttpResponse
import tempfile

# --- Função utilitária ---
def normalize_cols(df):
    # Remove acentos, pontos, espaços, barra e deixa tudo minúsculo e com _ para facilitar buscas
    df.columns = (
        df.columns
        .str.strip()
        .str.lower()
        .str.normalize('NFKD').str.encode('ascii', errors='ignore').str.decode('utf-8')
        .str.replace('.', '', regex=False)
        .str.replace('/', '', regex=False)
        .str.replace('  ', ' ', regex=False)
        .str.replace(' ', '_', regex=False)
    )
    return df

# --- HOME ---
def home(request):
    return render(request, 'autouau/home.html')

# --- PROCESSAR ---
def processar(request):
    if request.method == 'POST':
        tipo_base = request.POST.get('tipo_base')
        files = request.FILES.getlist('files')

        if tipo_base == 'polis':
            if len(files) != 3:
                return render(request, 'autouau/home.html', {
                    'error': "Para UAU-Polis, selecione exatamente 3 arquivos.",
                    'selected_tipo': 'polis'
                })
            return processar_polis(files, request)

        elif tipo_base == 'localiza':
            if len(files) != 5:
                return render(request, 'autouau/home.html', {
                    'error': "Para UAU-Localiza, selecione exatamente 5 arquivos.",
                    'selected_tipo': 'localiza'
                })
            return processar_localiza(files, request)
        
        elif tipo_base == 'Grupo-Real':
            if len(files) != 3:
                return render(request, 'autouau/home.html', {
                    'error': "Para Grupo-Real, selecione exatamente 3 arquivos.",
                    'selected_tipo': 'Grupo-Real'
                })
            return processar_grupo_real(files, request)

        else:
            return render(request, 'autouau/home.html', {
                'error': "Selecione o tipo de Base."
            })

    else:
        return render(request, 'autouau/home.html')

# --- PROCESSAR POLIS ---
def processar_polis(files, request):
    try:
        file_dict = {f.name.lower(): f for f in files}
        base_file = next(v for k, v in file_dict.items() if "base" in k and "antiga" not in k)
        cpf_file = next(v for k, v in file_dict.items() if "cpf" in k)
        antiga_file = next(v for k, v in file_dict.items() if "antiga" in k)

        # Leitura e normalização dos arquivos
        base = normalize_cols(pd.read_excel(base_file))
        cpf = normalize_cols(pd.read_excel(cpf_file))
        base_antiga = normalize_cols(pd.read_excel(antiga_file))

        # Verificação de colunas obrigatórias
        for col in ['tipo', 'cod_cli', 'parcela', 'vlr_parcela', 'dias_atraso', 'venda', 'nome_cliente']:
            if col not in base.columns:
                return render(request, 'autouau/home.html', {
                    'error': f"Base.xlsx está sem a coluna obrigatória: '{col}' (colunas encontradas: {base.columns.tolist()})",
                    'selected_tipo': 'polis'
                })

        # 1. Limpeza inicial
        base = base[base["tipo"] != "1 - Custas"]
        base = base[~((base["tipo"] == "e - entrada") & (base["parcela"] == 1))]

        # 2. Remover colunas desnecessárias (primeira leva)
        colunas_remover = [
            "dt_vencimento", "dt_prorrogacao", "principal", "vlr_original_juros_correcao",
            "principal_juros", "vlr_juros", "correcao", "multa", "juros_atraso", "desc_antecipacao",
            "correcao_atr", "residuo", "vlr_parc_residuo", "vlr_tx_boleto", "vlr_desc_custa",
            "vlr_desc_imposto", "no_de_parcela", "tot_parc", "status_da_venda", "cobranca_venda",
            "escritura_venda", "no_parc_atraso", "descricao_da_empresa"
        ]
        base = base.drop(columns=[c for c in colunas_remover if c in base.columns])

        # 3. Calcular "Vlr. Total" por cliente
        vlr_total = base.groupby("cod_cli")["vlr_parcela"].sum().reset_index()
        vlr_total.columns = ["cod_cli", "vlr_total"]
        base = base.merge(vlr_total, on="cod_cli", how="left")

        # 4. Calcular "Atraso Real"
        atraso_real = base.groupby("cod_cli")["dias_atraso"].max().reset_index()
        atraso_real.columns = ["cod_cli", "atraso_real"]
        base = base.merge(atraso_real, on="cod_cli", how="left")

        # 5. Calcular "Qtd Parc"
        qtd_parc = base.groupby("cod_cli")["parcela"].count().reset_index()
        qtd_parc.columns = ["cod_cli", "qtd_parc"]
        base = base.merge(qtd_parc, on="cod_cli", how="left")

        # 6. Remover duplicidades por "cod_cli"
        base = base.drop_duplicates(subset="cod_cli", keep="first")

        # 7. Buscar CPF correspondente
        col_cod_cli = next((c for c in cpf.columns if "cod" in c and "cli" in c), None)
        col_cpf_cnpj = next((c for c in cpf.columns if "cpf" in c and "cnpj" in c), None)
        if not col_cod_cli or not col_cpf_cnpj:
            return render(request, 'autouau/home.html', {
                'error': f"CPF.xlsx precisa ter as colunas 'Cod. Cli.' e 'CPF / CNPJ'. Colunas encontradas: {cpf.columns.tolist()}",
                'selected_tipo': 'polis'
            })
        base = base.merge(
            cpf[[col_cod_cli, col_cpf_cnpj]].rename(columns={col_cod_cli: "cod_cli", col_cpf_cnpj: "cpf_cnpj"}),
            on="cod_cli", how="left"
        )

        # 8. Buscar Status Virtua
        col_base_antiga_cpf = next((c for c in base_antiga.columns if "cpf" in c and "cnpj" in c), None)
        col_status = next((c for c in base_antiga.columns if "status" in c), None)
        if not col_base_antiga_cpf or not col_status:
            return render(request, 'autouau/home.html', {
                'error': f"Base_Antiga.xlsx precisa ter colunas 'CPF/CNPJ' e 'Status Virtua'. Colunas encontradas: {base_antiga.columns.tolist()}",
                'selected_tipo': 'polis'
            })
        base = base.merge(
            base_antiga[[col_base_antiga_cpf, col_status]].rename(columns={col_base_antiga_cpf: "cpf_cnpj", col_status: "status_virtua"}),
            on="cpf_cnpj", how="left"
        )
        base["status_virtua"] = base["status_virtua"].fillna("NOVO")

        # 9. Remover duplicidades FINAIS por "cpf_cnpj"
        base = base.drop_duplicates(subset="cpf_cnpj", keep="first")

        # 10. Remover colunas finais indesejadas
        colunas_remover_finais = ["dias_atraso", "vlr_parcela", "parcela", "tipo"]
        base = base.drop(columns=[c for c in colunas_remover_finais if c in base.columns])

        # 11. Ordenar as colunas finais
        ordem = [
            "nome_cliente",
            "cpf_cnpj",
            "cod_cli",
            "qtd_parc",
            "atraso_real",
            "vlr_total",
            "venda",
            "status_virtua"
        ]
        colunas_extras = [col for col in base.columns if col not in ordem]
        base = base[ordem + colunas_extras]

        with tempfile.NamedTemporaryFile(suffix='.xlsx', delete=False) as tmp:
            base.to_excel(tmp.name, index=False)
            tmp.seek(0)
            excel_data = tmp.read()
        response = HttpResponse(
            excel_data,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = 'attachment; filename=resultado_uaus_polis.xlsx'
        return response

    except Exception as e:
        return render(request, 'autouau/home.html', {
            'error': f"Erro ao processar UAU-Polis: {str(e)}",
            'selected_tipo': 'polis'
        })


def processar_localiza(files, request):
    import pandas as pd
    import tempfile
    from django.http import HttpResponse

    try:
        # --- 1. Mapeia arquivos ---
        file_dict = {f.name.lower(): f for f in files}
        base_file = next(v for k, v in file_dict.items() if "base" in k and "antiga" not in k)
        cpf_file = next(v for k, v in file_dict.items() if "cpf.xlsx" in k and "cad" not in k)
        cad_vendas_file = next(v for k, v in file_dict.items() if "venda" in k)
        cad_cpf_file = next(v for k, v in file_dict.items() if "cad_cpf" in k or "cadcpf" in k)
        antiga_file = next((v for k, v in file_dict.items() if "antiga" in k), None)

        # --- 2. Lê planilhas com nomes exatos de coluna ---
        base_df = pd.read_excel(base_file, dtype=str)
        cpf_df = pd.read_excel(cpf_file, dtype=str)
        cad_vendas_df = pd.read_excel(cad_vendas_file, dtype=str)
        cad_cpf_df = pd.read_excel(cad_cpf_file, dtype=str)
        base_antiga_df = pd.read_excel(antiga_file, dtype=str) if antiga_file else None

        # --- 3. Remover linhas do Tipo ---
        base_df = base_df[~base_df["Tipo"].isin(["1 - Custas", "SDD - SALDO DISTRATO"])]

        # --- 4. Excluir vendas que estão na Cad_vendas.xlsx (Venda) ---
        vendas_excluir = set(cad_vendas_df["Venda"].dropna().astype(str).str.strip())
        base_df = base_df[~base_df["Venda"].astype(str).str.strip().isin(vendas_excluir)]

        # --- 5. Adiciona CPF à base usando Cód. Cli. ---
        cpf_map = cpf_df[["Cód. Cli.", "CPF / CNPJ"]].drop_duplicates(subset="Cód. Cli.")
        base_df = base_df.merge(cpf_map, how="left", left_on="Cód. Cli.", right_on="Cód. Cli.")

        # --- 6. Excluir clientes bloqueados ---
        cpfs_excluir = set(
            cad_cpf_df["CPF / CGC"].fillna('').astype(str).str.strip().str.replace(".", "").str.zfill(11)
        )
        base_df["CPF / CNPJ"] = base_df["CPF / CNPJ"].fillna('').astype(str).str.strip().str.replace(".", "").str.zfill(11)
        base_df = base_df[~base_df["CPF / CNPJ"].isin(cpfs_excluir)]

        # --- 7. Remover colunas desnecessárias (não removemos mais 'Descrição da Obra') ---
        colunas_remover = [
            "Dt. Vencimento", "Dt. Prorrogação", "Principal", "Vlr. Original + Juros + Correção",
            "Principal + Juros", "Vlr. Juros", "Correção", "Multa", "Juros Atraso", "Desc. Antecipação",
            "Correção Atr.", "Resíduo", "Vlr. Parc. + Resíduo", "Vlr. Tx. Boleto", "Vlr. Desc. Custa",
            "Vlr. Desc. Imposto", "Nº de Parcela", "Tot. Parc.", "Status da Venda", "Cobrança Venda",
            "Escritura Venda", "Nº Parc. Atraso", "Descrição da Empresa",  # ← mantivemos 'Descrição da Obra'
            "Competência"
        ]
        base_df = base_df.drop(columns=[c for c in colunas_remover if c in base_df.columns])

        # --- 8. Tipos de dados ---
        base_df["Vlr. Parcela"] = base_df["Vlr. Parcela"].astype(float)
        base_df["Dias Atraso"] = base_df["Dias Atraso"].astype(int)

        # --- 9. Remove parcelas residuais ---
        base_df = base_df[base_df["Vlr. Parcela"] > 0.01]

        # --- 10. Agregação por CPF ---
        agg_df = base_df.groupby("CPF / CNPJ").agg({
            "Vlr. Parcela": "sum",
            "Dias Atraso": "max",
            "Parcela": "count"
        }).reset_index().rename(columns={
            "Vlr. Parcela": "Vlr. Total",
            "Dias Atraso": "Atraso Real",
            "Parcela": "Qtd Parc"
        })

        # --- 11. Dados representativos do maior atraso (incluindo 'Descrição da Obra') ---
        idx_max = base_df.groupby("CPF / CNPJ")["Dias Atraso"].idxmax()
        reps = base_df.loc[idx_max, [
            "CPF / CNPJ", "Nome Cliente", "Cód. Cli.", "Empresa",
            "Obra", "Descrição da Obra",  # ← ajustado: capturar também
            "Venda", "Parcela"
        ]]

        # Merge final
        result_df = agg_df.merge(reps, on="CPF / CNPJ", how="left")

        # --- 12. Filtrar atraso entre 31 e 120 dias ---
        result_df = result_df[(result_df["Atraso Real"] >= 31) & (result_df["Atraso Real"] <= 120)]

        # --- 13. Adicionar Status Virtua ---
        if base_antiga_df is not None and "CPF/CNPJ" in base_antiga_df.columns and "Status Virtua" in base_antiga_df.columns:
            base_antiga_df["CPF/CNPJ"] = base_antiga_df["CPF/CNPJ"].fillna('').astype(str).str.strip().str.replace(".", "").str.zfill(11)
            status_map = base_antiga_df[["CPF/CNPJ", "Status Virtua"]].drop_duplicates("CPF/CNPJ")
            result_df = result_df.merge(
                status_map, how="left", left_on="CPF / CNPJ", right_on="CPF/CNPJ"
            )
            result_df["Status Virtua"] = result_df["Status Virtua"].fillna("Novo")
            result_df = result_df.drop(columns=["CPF/CNPJ"])
        else:
            result_df["Status Virtua"] = "Novo"

        # --- 14. Ordenar colunas finais (incluindo 'Descrição da Obra') ---
        colunas_finais = [
            "Nome Cliente", "CPF / CNPJ", "Cód. Cli.", "Qtd Parc",
            "Atraso Real", "Vlr. Total", "Venda", "Status Virtua",
            "Empresa", "Obra", "Descrição da Obra",  # ← ajustado: ordenar também
            "Parcela"
        ]
        colunas_existentes = [c for c in colunas_finais if c in result_df.columns]
        result_df = result_df[colunas_existentes]

        # --- 15. Exporta para Excel ---
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            result_df.to_excel(tmp.name, index=False)
            tmp.seek(0)
            excel_data = tmp.read()
        response = HttpResponse(
            excel_data,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        response["Content-Disposition"] = "attachment; filename=resultado_uaus_localiza.xlsx"
        return response

    except Exception as e:
        return render(request, "autouau/home.html", {
            "error": f"Erro ao processar UAU-Localiza: {str(e)}",
            "selected_tipo": "localiza"
        })

        

def processar_grupo_real(files, request):
    import pandas as pd
    import tempfile

    try:
        # --- 1. Arquivos mapeados ---
        file_dict = {f.name.lower(): f for f in files}
        base_file = next(v for k, v in file_dict.items() if "base" in k and "antiga" not in k)
        base_antiga_file = next(v for k, v in file_dict.items() if "antiga" in k)
        parcelas_file = next(v for k, v in file_dict.items() if "parcela" in k)

        # --- 2. Lê os arquivos ---
        df_base = pd.read_excel(base_file)
        df_antiga = pd.read_excel(base_antiga_file)
        df_parcelas = pd.read_excel(parcelas_file)

        # --- 3. Funções auxiliares ---
        def parse_empreendimento(row):
            parts = str(row).split()
            empreendimento = ' '.join(parts[4:])
            qd_lote = ' '.join(parts[:4])
            return pd.Series([empreendimento, qd_lote], index=['Empreendimento', 'qd e Lote'])

        def enrich_data(dataframe):
            max_delays = dataframe.groupby('ID')['Dias de Atraso'].max()
            total_values = dataframe.groupby('ID')['Vlr. Operação'].sum()
            parcel_counts = dataframe['ID'].value_counts()
            dataframe['Atraso Real'] = dataframe['ID'].map(max_delays)
            dataframe['Vlr Total'] = dataframe['ID'].map(total_values)
            dataframe['Qtd Parc'] = dataframe['ID'].map(parcel_counts)

        def create_id_column(dataframe):
            dataframe[['Prefixo', 'Venda', 'Sufixo']] = dataframe['Núm. Operação'].astype(str).str.split('-', expand=True)
            dataframe['ID'] = dataframe['Doc. Parceiro'].astype(str) + '-' + dataframe['Venda'].astype(str)
            dataframe.drop(columns=['Prefixo', 'Venda', 'Sufixo'], inplace=True)

        # --- 4. Empreendimentos selecionados ---
        empreendimentos_selecionados = [
            "RESIDENCIAL SANTA FE ANICUNS - LAGO DO SOL",
            "RESIDENCIAL PORTO REAL", "RESIDENCIAL SANTA FE III", "LOTEAMENTO SANTA FE EXTENSAO - TC (AVULSOS)", "RESIDENCIAL ALTO DO BONFIM",
            "RESIDENCIAL ALTO DO BONFIM - TEODORO", "RESIDENCIAL SANTORINI I - VHS"
        ]
        empreendimentos_61 = [
            "RESIDENCIAL BOSQUE DAS AGUAS", "RESIDENCIAL BUENA VISTA I", "RESIDENCIAL BUENA VISTA II",
            "LOTEAMENTO DONA ZIZINHA", "RESIDENCIAL MAURIVAN PUCCI", "RESIDENCIAL PARAISO 3M",
            "RESIDENCIAL PARAISO 3M - TC (AVULSOS)", "LOTEAMENTO PRIMAVERA", "LOTEAMENTO SOLAR MONTE CRISTO - AF (AVULSOS)",
            "LOTEAMENTO ANA BRANDAO II", "LOTEAMENTO GOYAZ PARK - TB (AVULSOS)", "LOTEAMENTO MAR DEL PLATA",
            "RESIDENCIAL JARDIM LOUZANDES", "RESIDENCIAL EDILBERTO NASCIMENTO"
        ]

        # --- 5. Parse e limpeza inicial ---
        df_base[['Empreendimento', 'Qd e Lote']] = df_base['Nome Empreendimento'].apply(parse_empreendimento)
        df_base['Núm. Operação'] = df_base['Núm. Operação'].astype(str).str.replace(" ", "")
        for col in ['Tel. Parceiro 1', 'Tel. Parceiro 2', 'Tel. Parceiro 3', 'Tel. Parceiro 4']:
            if col in df_base.columns:
                df_base[col] = df_base[col].astype(str).str.replace(" ", "")

        # --- 6. Filtro por empreendimento e atraso ---
        df_selecionados = df_base[df_base['Empreendimento'].isin(empreendimentos_selecionados)]
        df_61 = df_base[df_base['Empreendimento'].isin(empreendimentos_61)]

        df_selecionados = df_selecionados[df_selecionados['Dias de Atraso'] >= 31]
        df_61 = df_61[df_61['Dias de Atraso'] >= 61]

        # --- 7. Criar coluna ID ---
        create_id_column(df_selecionados)
        create_id_column(df_61)

        # --- 8. Concatenar para Parcelas Geral ---
        df_parcelas_geral = pd.concat([df_selecionados, df_61], ignore_index=True)

        # --- 9. Enriquecer dados ---
        enrich_data(df_selecionados)
        enrich_data(df_61)

        # --- 10. Remover duplicatas por ID ---
        df_selecionados = df_selecionados.drop_duplicates(subset='ID')
        df_61 = df_61.drop_duplicates(subset='ID')

        # --- 11. Remover colunas desnecessárias ---
        columns_to_remove = ['Nome Empreendimento', 'Data de Vencimento', 'Data Entrou na Cobrança', 'Dias de Atraso', 'Data Atualizada', 
            'Vlr. Operação', 'Vlr. Juros', 'Vlr. Multa', 'Renegociada?', 'Endereço', 'Nome Bairro', 'Cód. CEP', 'Cidade', 
            'UF', 'Tel. Parceiro 1', 'Tel. Parceiro 2', 'Tel. Parceiro 3', 'Tel. Parceiro 4', 'E-mail Parceiro']
        for cols in [df_selecionados, df_61]:
            for col in columns_to_remove:
                if col in cols.columns:
                    cols.drop(columns=[col], inplace=True)
        # df_parcelas_geral mantém todas as colunas para ser "Parcelas Geral"

        # --- 12. Remover Núm. Operação já presente em Parcelas.xlsx (aba "Parcelas Geral") ---
        num_operacoes_parcelas = set(df_parcelas['Operação'].astype(str))
        df_parcelas_geral = df_parcelas_geral[~df_parcelas_geral['Núm. Operação'].astype(str).isin(num_operacoes_parcelas)]

        # --- 13. Criar planilha Distribuição (concat de ambos sem duplicata de ID) ---
        df_distribuicao = pd.concat([df_selecionados, df_61], ignore_index=True)

        # --- 14. Adicionar coluna Status cruzando com Base_Antiga ---
        df_antiga_map = df_antiga[['CPF/CNPJ', 'Status Virtua']].drop_duplicates('CPF/CNPJ')
        # Vamos fazer merge usando Doc. Parceiro ~ CPF/CNPJ
        df_distribuicao['Status'] = df_distribuicao['Doc. Parceiro'].map(
            df_antiga_map.set_index('CPF/CNPJ')['Status Virtua']
        )
        df_distribuicao['Status'] = df_distribuicao['Status'].fillna('NOVO')

        # --- 15. Salvar Excel com 4 abas ---
        with tempfile.NamedTemporaryFile(suffix='.xlsx', delete=False) as tmp:
            with pd.ExcelWriter(tmp.name) as writer:
                df_selecionados.to_excel(writer, sheet_name='31 dias', index=False)
                df_61.to_excel(writer, sheet_name='61 dias', index=False)
                df_distribuicao.to_excel(writer, sheet_name='Distribuição', index=False)
                df_parcelas_geral.to_excel(writer, sheet_name='Parcelas Geral', index=False)
            tmp.seek(0)
            excel_data = tmp.read()
        response = HttpResponse(
            excel_data,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = 'attachment; filename=resultado_grupo_real.xlsx'
        return response

    except Exception as e:
        return render(request, "autouau/home.html", {
            "error": f"Erro ao processar Grupo-Real: {str(e)}",
            "selected_tipo": "Grupo-Real"
        })