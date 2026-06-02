import pandas as pd
from pathlib import Path
import clts_pcp as clts
import config

def parse_excel_file(ficheiro: Path, verbose: bool = True) -> pd.DataFrame:
    """
    Reads a single HGP Excel file starting from row 7 (skiprows=6), 
    cleans column names, filters out empty structures, and standardizes datetimes.
    """
    if verbose:
        print(f"A processar ficheiro: {ficheiro.name}")
        
    # Read the data, skipping the metadata rows
    df = pd.read_excel(ficheiro, skiprows=6)
    
    if df.empty:
        return pd.DataFrame()

    # Clean up column names: strip spaces, convert to lowercase, remove accents/symbols
    novas_colunas = []
    for col in df.columns:
        col_limpa = str(col).strip().lower()
        col_limpa = (col_limpa.replace(' ', '')
                              .replace('(', '')
                              .replace(')', '')
                              .replace('€', 'eur')
                              .replace('í', 'i'))
        novas_colunas.append(col_limpa)
    df.columns = novas_colunas

    # Drop the index/unnamed column if it exists
    if 'unnamed:0' in df.columns:
        df = df.drop(columns=['unnamed:0'])

    # Rename to match standard HGP system column names
    df = df.rename(columns={
        'data_de_inicio_de_carregamento': 'data_inicio',
        'data de fim de carregamento': 'data_fim'
    })

    # Standardize 'data_inicio' datetime formatting
    if 'data_inicio' in df.columns:
        df['data_inicio'] = pd.to_datetime(
            df['data_inicio'], 
            format='%d/%m/%Y %H:%M', 
            errors='coerce'
        ).dt.strftime('%Y-%m-%d %H:%M:%S')

    # Standardize 'data_fim' datetime formatting
    if 'data_fim' in df.columns:
        df['data_fim'] = pd.to_datetime(
            df['data_fim'], 
            format='%d/%m/%Y %H:%M', 
            errors='coerce'
        ).dt.strftime('%Y-%m-%d %H:%M:%S')

    # Inject the safe, normalized filepath metadata string
    caminho_seguro = str(ficheiro).replace('\\', '/')
    df['fonte_dados'] = caminho_seguro

    return df


def get_all_hgp_records(datapath: str, verbose: bool = True) -> list:
    """
    Scans the data path for all .xlsx files, processes them, concatenates
    them into a single table, fills missing spaces, and returns a list of dictionaries.
    """
    pasta_hgp = Path(datapath)
    lista_dataframes = []

    if not pasta_hgp.exists():
        clts.elapt["No Excel files found to process A"] = clts.deltat(config.TSTART)
        raise FileNotFoundError(f"Pasta de dados não encontrada: {pasta_hgp}")

    # Discover and process all matching Excel spreadsheet files
    ficheiros_excel = list(pasta_hgp.rglob("*.xlsx"))
    
    for ficheiro in ficheiros_excel:
        try:
            df = parse_excel_file(ficheiro, verbose=verbose)
            if not df.empty:
                lista_dataframes.append(df)
        except Exception as e:
            if verbose:
                print(f"Erro ao processar ficheiro individual {ficheiro.name}: {e}")
            continue

    if lista_dataframes:
        # Combine everything into a monolithic table matrix
        tabela_final = pd.concat(lista_dataframes, ignore_index=True)
        tabela_final = tabela_final.fillna('')
        
        # Translate the records into basic dictionaries for database writers
        registos = tabela_final.to_dict('records')
        
        clts.elapt[f"Data Wrangling successful ({len(registos)} sessões lidas)"] = clts.deltat(config.TSTART)
        return registos
    else:
        clts.elapt["No Excel files found to process A"] = clts.deltat(config.TSTART)
        return []