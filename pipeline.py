import json
import socket
import clts_pcp as clts
import config

from data_parser import get_all_hgp_records
from db_writer import write_to_db, InsertResult
from notifier import send_notification

def run_pipeline(env: str, get_secret, user: str, context: str) -> InsertResult:
    """
    Main orchestration function for the HGP Pipeline.
    1. Extracts and parses data.
    2. Writes data to all databases configured for the user.
    3. Sends execution notifications.
    """
    # Initialize Context and Timing
    clts.setcontext(context)
    clts.elapt["Setup OK"] = clts.deltat(config.TSTART)
    
    # ---------------------------------------------------------
    # 1. DATA EXTRACTION
    # ---------------------------------------------------------
    try:
        registos = get_all_hgp_records(config.DATAPATH, verbose=config.VERBOSE)
    except Exception as e:
        print(f"Failed to parse data: {e}")
        registos = []
        
    grand_total = InsertResult()
    
    if not registos:
        print("No records found to insert.")
        return grand_total

    # ---------------------------------------------------------
    # 2. DATABASE UPSERTS
    # ---------------------------------------------------------
    # Fetch the list of databases this user should write to (e.g., ["tidb", "mongodb"])
    dblist_raw = get_secret(f"{user}-dblist.json")
    dblist = json.loads(dblist_raw) if dblist_raw else []
    
    if config.VERBOSE:
        print(f"Target databases found: {dblist}")

    for db_name in dblist:
        clts.elapt[f"Connecting to {db_name}..."] = clts.deltat(config.TSTART)
        try:
            dbcreds_raw = get_secret(f"{user}-{db_name}.json")
            if not dbcreds_raw:
                print(f"Missing credentials for {db_name}, skipping.")
                continue
                
            dbcreds = json.loads(dbcreds_raw)
            
            # Delegate the actual writing to our dbwriter dispatcher
            result = write_to_db(dbcreds, registos)
            grand_total += result
            
            # Log successful inserts
            clts.elapt[f"{db_name} -> {result}"] = clts.deltat(config.TSTART)
            if config.VERBOSE:
                print(f"[{db_name}] {result}")
                
        except Exception as e:
            # Catch errors gracefully so one failing DB doesn't stop the others
            grand_total.errors += 1
            clts.elapt[f"[{db_name}] Error: {e}"] = clts.deltat(config.TSTART)
            print(f"[{db_name}] Erro: {e}")

    clts.elapt[f"Summary: {grand_total}"] = clts.deltat(config.TSTART)
    clts.elapt["Before email notification"] = clts.deltat(config.TSTART)

    # ---------------------------------------------------------
    # 3. NOTIFICATION
    # ---------------------------------------------------------
    if config.SEND_MAIL and config.EMAIL_ADDRESSES:
        log_text = clts.listtimes()
        subject = f"HGP EV-Charging | {context}"
        
        # Plain text body
        text = f"{log_text}\n\nEsta é uma mensagem automática."
        
        # HTML styled body replicating your original format
        html = (
            "<html><body style='font-family: Arial, sans-serif;'>"
            f"<h2 style='color: #2e6c80;'>HGP Pipeline Execution</h2>"
            f"<div style='background-color: #f4f4f4; padding: 15px; border-left: 5px solid #2e6c80;'>"
            f"{log_text.replace(chr(10), '<br>')}"  # Safely replace newlines with HTML breaks
            f"</div>"
            f"<p style='font-size: 0.8em; color: #666;'>"
            f"Automated notification from <b>{context}</b>"
            f"</p></body></html>"
        )
        
        try:
            send_notification(env, get_secret, subject, text, html, config.EMAIL_ADDRESSES)
            clts.elapt["Email sent successfully"] = clts.deltat(config.TSTART)
        except Exception as e:
            print(f"Email error: {e}")
            clts.elapt[f"Email error: {e}"] = clts.deltat(config.TSTART)

    return grand_total