import os
import sys

def detect_environment() -> str:
    """Detects the execution environment: google_colab | render | flask/local"""
    if 'google.colab' in sys.modules:
        return "google_colab"
    if os.environ.get('RENDER') == 'true':
        return "render"
    return "flask"

def make_secret_getter(env: str):
    """Returns the appropriate secret fetching function based on the environment."""
    if env == "google_colab":
        from google.colab import userdata
        return userdata.get
    else:
        # Load local .env variables if running locally via Flask/Render
        try:
            from dotenv import load_dotenv
            load_dotenv()
        except ImportError:
            pass
        return os.environ.get