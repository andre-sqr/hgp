from pathlib import Path
from env_utils import detect_environment, make_secret_getter

# 1. Initialize environment and secret getter
ENV = detect_environment()
get_secret = make_secret_getter(ENV)

# 2. Base Configuration Parameters
VERBOSE = True
SEND_MAIL = True
INSERT_MODE = get_secret("INSERT_MODE") or "ignore"

# 3. Path Management (Adapted from original HGP app.py)
BASE_DIR = Path.cwd()
if ENV == "google_colab":
    DATAPATH = "/content/data/hgp"
else:
    DATAPATH = str(BASE_DIR / "data" / "hgp")

# 4. Email Configuration
# Fetches the "andrebasiq@gmail.com,andrebsqr@gmail.com" string and formats it into a list
tmp_addresses = get_secret("PIPELINE_EMAILS")
EMAIL_ADDRESSES = [e.strip() for e in tmp_addresses.split(',')] if tmp_addresses else []

# 5. Global State (Used by clts to track execution time)
TSTART = None