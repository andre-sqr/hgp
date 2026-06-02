import os
import sys
import io
import socket
import clts_pcp as clts

from env_utils import detect_environment, make_secret_getter
from pipeline import run_pipeline
import config

# ---------------------------------------------------------
# 1. Environment & Setup
# ---------------------------------------------------------
ENV = detect_environment()
get_secret = make_secret_getter(ENV)

hostname = socket.gethostname()
try:
    import requests
    ip = requests.get("https://api.ipify.org", timeout=5).text
except Exception:
    ip = "unknown"

user = get_secret("USER") or "default_user"

# Context building for logs and emails
if ENV == "flask":
    script = os.path.basename(__file__) if '__file__' in globals() else "app.py"
    channel = "flask_app"
else:
    script = "colab_notebook"
    channel = f"{user}_colab"

context = f"{hostname} ({ip}) | {user} | {channel} | {script}"
print("Context:", context)

# ---------------------------------------------------------
# 2. Execution Routing (Colab vs Flask)
# ---------------------------------------------------------
if ENV == "google_colab":
    # If in Colab, just run the pipeline directly.
    config.TSTART = clts.getts()
    result = run_pipeline(ENV, get_secret, user, context)
    print("\nPipeline concluído:", result)

else:
    # If in Flask/Render, spin up the Web UI and API Endpoints
    from flask import Flask, jsonify, render_template_string, request
    
    app = Flask(__name__)

    # Replicating the clean Fronius Web UI layout tailored for HGP
    UI_HTML = """
    <!DOCTYPE html>
    <html lang="pt">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>HGP Pipeline</title>
        <style>
            * { box-sizing: border-box; margin: 0; padding: 0; }
            body { background: #f1f5f9; color: #0f172a; font-family: 'Inter', sans-serif; display: flex; flex-direction: column; align-items: center; padding: 2rem 1rem; }
            header { width: 100%; max-width: 900px; margin-bottom: 2rem; border-bottom: 1px solid #cbd5e1; padding-bottom: 1rem; display: flex; align-items: baseline; gap: 1rem; }
            header h1 { font-size: 1.5rem; color: #0c55e8; }
            header span { font-size: 0.8rem; color: #64748b; }
            .card { width: 100%; max-width: 900px; background: #fff; border: 1px solid #cbd5e1; border-radius: 8px; padding: 1.5rem; margin-bottom: 1.5rem; }
            button { width: 100%; max-width: 900px; padding: 1rem; background: #0c55e8; color: #fff; font-size: 1rem; font-weight: bold; border: none; border-radius: 8px; cursor: pointer; margin-bottom: 1.5rem; }
            button:disabled { background: #cbd5e1; cursor: not-allowed; }
            #log { width: 100%; max-width: 900px; background: #f8fafc; border: 1px solid #cbd5e1; padding: 1rem; font-family: monospace; white-space: pre-wrap; height: 300px; overflow-y: auto; display: none; }
            .summary-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 1rem; text-align: center; }
            .stat .val { font-size: 1.8rem; font-weight: bold; color: #0c55e8; }
            .stat .lbl { font-size: 0.8rem; color: #64748b; }
        </style>
    </head>
    <body>
        <header>
            <h1>HGP EV-Charging</h1>
            <span>{{ context }}</span>
        </header>

        <div class="card">
            <h2>Configuration</h2>
            <p><strong>Environment:</strong> {{ env }}</p>
            <p><strong>Insert Mode:</strong> {{ insert_mode }}</p>
            <p><strong>Target Path:</strong> {{ datapath }}</p>
        </div>

        <button id="runBtn" onclick="runPipeline()">Run Pipeline</button>

        <div class="card" id="summaryCard" style="display:none">
            <h2>Results</h2>
            <div class="summary-grid">
                <div class="stat"><div class="val" id="sInserted">-</div><div class="lbl">Inserted</div></div>
                <div class="stat"><div class="val" id="sSkipped">-</div><div class="lbl">Skipped / Duplicates</div></div>
                <div class="stat"><div class="val" id="sErrors">-</div><div class="lbl">Errors</div></div>
            </div>
        </div>

        <div id="log"></div>

        <script>
            async function runPipeline() {
                const btn = document.getElementById('runBtn');
                const log = document.getElementById('log');
                
                btn.disabled = true;
                btn.textContent = "Running...";
                log.style.display = 'block';
                log.innerHTML = 'Starting pipeline...\\n';
                document.getElementById('summaryCard').style.display = 'none';

                try {
                    const resp = await fetch('/run', { method: 'POST' });
                    const data = await resp.json();
                    
                    log.innerHTML = data.log.join('\\n');
                    
                    if (data.status === 'ok') {
                        document.getElementById('summaryCard').style.display = 'block';
                        document.getElementById('sInserted').textContent = data.inserted;
                        document.getElementById('sSkipped').textContent = data.skipped;
                        document.getElementById('sErrors').textContent = data.errors;
                    } else {
                        log.innerHTML += '\\nPipeline Error: ' + data.error;
                    }
                } catch (e) {
                    log.innerHTML += '\\nNetwork Error: ' + e.message;
                } finally {
                    btn.disabled = false;
                    btn.textContent = "Run Pipeline";
                }
            }
        </script>
    </body>
    </html>
    """

    @app.route("/")
    def index():
        return render_template_string(
            UI_HTML,
            context=context,
            env=ENV,
            insert_mode=config.INSERT_MODE,
            datapath=config.DATAPATH
        )

    @app.route("/run", methods=["POST"])
    def run_endpoint():
        """
        API endpoint triggered by the frontend UI.
        Captures Python's stdout (print statements) to send back as logs to the browser.
        """
        buf = io.StringIO()
        old_out = sys.stdout
        sys.stdout = buf  # Redirect prints to buffer
        
        config.TSTART = clts.getts()
        
        try:
            result = run_pipeline(ENV, get_secret, user, context)
            
            sys.stdout = old_out # Restore prints
            log_lines = buf.getvalue().splitlines()
            
            return jsonify({
                "status": "ok",
                "inserted": result.inserted,
                "skipped": result.skipped,
                "errors": result.errors,
                "log": log_lines
            })
            
        except Exception as e:
            sys.stdout = old_out
            return jsonify({
                "status": "error",
                "error": str(e),
                "log": buf.getvalue().splitlines()
            }), 500

    if __name__ == '__main__':
        app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5000)), debug=True, use_reloader=False)