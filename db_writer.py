import json
import socket
import ssl
import pymysql
from pymongo import MongoClient
import certifi
import clts_pcp as clts

import importlib

# Dynamic import for config with a minimal fallback to avoid import-time
# failures in analysis environments where local modules may not be resolvable.
try:
    config = importlib.import_module('config')
except Exception:
    class _DummyConfig:
        TSTART = {}

    config = _DummyConfig()

# Track metrics cleanly across different database engines
class InsertResult:
    def __init__(self):
        self.inserted = 0
        self.skipped = 0
        self.errors = 0

    def __iadd__(self, other: "InsertResult"):
        self.inserted += other.inserted
        self.skipped += other.skipped
        self.errors += other.errors
        return self

    def __repr__(self):
        return f"inserted={self.inserted} | skipped={self.skipped} | errors={self.errors}"


def write_sql_tidb(dbcreds: dict, registos: list) -> InsertResult:
    """
    Handles batch-processing upserts into TiDB/MySQL database environments.
    """
    res = InsertResult()
    hostname = socket.gethostname()
    tstamp_seguro = config.TSTART.get('tt', 0) if isinstance(config.TSTART, dict) else 0
    
    # Establish connection with structural constraints from HGP logic
    connection = pymysql.connect(
        database=dbcreds.get('database'),
        host=dbcreds.get('dest_host'),
        port=dbcreds.get('port', 3306),
        user=dbcreds.get('username'),
        password=dbcreds.get('password'),
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=dbcreds.get('timeout', 10),
        ssl={"cert_reqs": ssl.CERT_NONE}
    )
    
    try:
        cursor = connection.cursor()

        # Step 1: Query existing entries to avoid processing duplicates
        cursor.execute("SELECT data_inicio, identificador FROM hgp_sessoes;")
        existing_records = {
            (str(row['data_inicio']), str(row['identificador']))
            for row in cursor.fetchall()
        }
        
        novos_para_inserir = []
        
        # Step 2: Validate and clean record items
        for reg in registos:
            di = str(reg.get('data_inicio'))
            idv = str(reg.get('identificador'))

            if not di or not idv or di == 'nan' or di == "":
                continue

            if (di, idv) not in existing_records:
                val_consumo = reg.get('consumo_kwh')
                val_custo = reg.get('custo_eur')

                try:
                    consumo = float(val_consumo) if val_consumo not in ["", None] else 0.0
                    custo = float(val_custo) if val_custo not in ["", None] else 0.0
                except (ValueError, TypeError):
                    consumo, custo = 0.0, 0.0

                utilizador = str(reg.get('utilizador', 'N/D')).replace("'", "")
                fonte = str(reg.get('fonte_dados', 'unknown')).replace("'", "")

                novos_para_inserir.append(
                    (
                        hostname,
                        tstamp_seguro,
                        di,
                        idv,
                        utilizador,
                        consumo,
                        custo,
                        fonte,
                    )
                )
            else:
                res.skipped += 1

        # Step 3: Run optimized batch inserts
        if novos_para_inserir:
            insert_sql = (
                "INSERT INTO hgp_sessoes "
                "(hostsource, tstamp, data_inicio, identificador, utilizador, consumo_kwh, custo_eur, fonte_dados) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
            )
            cursor.executemany(insert_sql, novos_para_inserir)
            connection.commit()
            res.inserted += len(novos_para_inserir)
            
    except Exception as e:
        res.errors += 1
        print(f"Error on SQL database processing: {e}")
    finally:
        if 'cursor' in locals() and cursor is not None:
            cursor.close()
        if 'connection' in locals() and connection is not None:
            connection.close()
            
    return res


def write_mongodb(dbcreds: dict, registos: list) -> InsertResult:
    """
    Handles cloud document insertions into MongoDB targets.
    """
    res = InsertResult()
    hostname = socket.gethostname()
    tstamp_seguro = config.TSTART.get('tt', 0) if isinstance(config.TSTART, dict) else 0
    
    # Resolve dynamic connection string formatting
    if "mongodb.net" in dbcreds.get('dest_host', ''):
        mongo_uri = (
            f"mongodb+srv://{dbcreds['username']}:{dbcreds['password']}@"
            f"{dbcreds['dest_host']}/{dbcreds['database']}?retryWrites=true&w=majority"
        )
    else:
        mongo_uri = (
            f"mongodb://{dbcreds['username']}:{dbcreds['password']}@"
            f"{dbcreds['dest_host']}/{dbcreds['database']}?ssl=true&authSource=admin"
        )

    try:
        client = MongoClient(
            mongo_uri,
            serverSelectionTimeoutMS=10000,
            tls=True,
            tlsAllowInvalidCertificates=True,
            tlsCAFile=certifi.where(),
        )
        
        collection = client[dbcreds.get('database')]['hgp_sessoes']
        
        # Get existing unique pairings from Mongo to evaluate deduplication
        existing_docs = collection.find({}, {"data_inicio": 1, "identificador": 1, "_id": 0})
        existing_mongo = {
            (str(doc.get("data_inicio")), str(doc.get("identificador")))
            for doc in existing_docs
        }
        
        novos_docs_mongo = []
        
        for reg in registos:
            di = str(reg.get('data_inicio'))
            idv = str(reg.get('identificador'))

            if not di or not idv or di == 'nan' or di == "":
                continue

            if (di, idv) not in existing_mongo:
                mongo_reg = reg.copy()
                mongo_reg['hostsource'] = hostname
                mongo_reg['tstamp'] = tstamp_seguro
                novos_docs_mongo.append(mongo_reg)
            else:
                res.skipped += 1
                
        if novos_docs_mongo:
            collection.insert_many(novos_docs_mongo)
            res.inserted += len(novos_docs_mongo)
            
    except Exception as e:
        res.errors += 1
        print(f"Error on MongoDB processing: {e}")
    finally:
        if 'client' in locals() and client is not None:
            client.close()
            
    return res


def write_to_db(dbcreds: dict, registos: list) -> InsertResult:
    """
    Central router/dispatcher mechanism that inspects dbms type configurations 
    and handles delegation to appropriate target handlers.
    """
    dbms = dbcreds.get('dbms', '').lower()

    if dbms == "sql":
        return write_sql_tidb(dbcreds, registos)
    elif dbms == "mongodb":
        return write_mongodb(dbcreds, registos)
    else:
        raise ValueError(f"DBMS não suportado: '{dbms}'")