"""Email the daily summary (Gmail SMTP with an app password by default)."""
import logging
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

log = logging.getLogger(__name__)


def send_email(cfg, password, subject, html_body, attachment, ca_bundle):
    ec = cfg["email"]
    if not (ec["to"] and ec["from"] and password):
        raise RuntimeError("email.to, email.from and SMTP_PASSWORD (in .env) are required to send email.")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = ec["from"]
    msg["To"] = ec["to"]
    msg.set_content("Your mail client doesn't show HTML. The full report is attached.")
    msg.add_alternative(html_body, subtype="html")
    path = Path(attachment)
    msg.add_attachment(path.read_bytes(), maintype="text", subtype="html", filename=path.name)

    context = ssl.create_default_context(cafile=ca_bundle)
    port = int(ec["smtp_port"])
    # 465 = TLS from the start; anything else (587) = plain connect + STARTTLS.
    # Avast's mail shield can't vet Gmail on 465 and serves an "untrusted root"
    # certificate there, while 587 verifies normally.
    if port == 465:
        smtp = smtplib.SMTP_SSL(ec["smtp_host"], port, context=context, timeout=60)
    else:
        smtp = smtplib.SMTP(ec["smtp_host"], port, timeout=60)
        smtp.starttls(context=context)
    with smtp:
        smtp.login(ec["from"], password)
        smtp.send_message(msg)
    log.info("Emailed report to %s", ec["to"])
