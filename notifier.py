import os
import json
import smtplib
import ssl
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import requests

def send_notification(env: str, get_secret, subject: str, text: str, html: str, email_addresses: list) -> None:
    """
    Central dispatcher for email notifications. Routes to Brevo (for Render) 
    or Gmail (for local/Colab) based on the current environment.
    """
    if not email_addresses:
        print(" Sem endereços de email configurados. Notificação ignorada.")
        return

    if env == "render":
        _send_brevo(subject, text, html, email_addresses)
    else:
        _send_gmail(get_secret, subject, text, html, email_addresses)


def _send_brevo(subject: str, text: str, html: str, addresses: list) -> None:
    """
    Sends emails using the Brevo API (ideal for Render deployments where SMTP might be blocked).
    """
    try:
        resp = requests.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={
                "api-key": os.getenv("BREVO_PASSWORD"),
                "Content-Type": "application/json",
            },
            json={
                "sender": {"email": os.getenv("BREVO_FROM")},
                "to": [{"email": e} for e in addresses],
                "subject": subject,
                "textContent": text,
                "htmlContent": html,
            },
            timeout=30,
        )
        resp.raise_for_status()
        print(" Notificação enviada via Brevo com sucesso.")
    except Exception as e:
        print(f" Falha ao enviar notificação via Brevo: {e}")
        raise


def _send_gmail(get_secret, subject: str, text: str, html: str, addresses: list) -> None:
    """
    Sends emails using Gmail SMTP via SSL (ideal for local and Colab execution).
    """
    # Fetching the specific JSON secret you provided earlier
    raw = get_secret("configGMail_TO.json")
    
    if not raw:
        raise ValueError("Credenciais Gmail em falta (configGMail_TO.json)")
        
    creds = json.loads(raw)
    
    message = MIMEMultipart("alternative")
    message["Subject"] = subject
    message["From"] = creds.get("UserFrom", creds.get("UserName"))
    message["To"] = ", ".join(addresses)
    message["Reply-To"] = creds.get("UserFrom", creds.get("UserName"))

    # Attach both plain text and HTML versions
    message.attach(MIMEText(text, "plain"))
    message.attach(MIMEText(html, "html"))

    ctx = ssl.create_default_context()
    
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ctx) as server:
            server.login(creds["UserName"], creds["UserPwd"])
            server.sendmail(creds["UserFrom"], addresses, message.as_string())
        print(" Notificação enviada via Gmail com sucesso.")
    except Exception as e:
        print(f" Falha ao enviar notificação via Gmail: {e}")
        raise