import smtplib
import os
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

SMTP_SERVER = 'smtp.gmail.com'
SMTP_PORT = 587
SENDER_EMAIL = os.getenv('SENDER_EMAIL', '')
SENDER_PASSWORD = os.getenv('SENDER_PASSWORD', '')

def send_email(to_email, subject, body, html_body=None):
    if not SENDER_EMAIL or not SENDER_PASSWORD:
        print("[EMAIL] SENDER_EMAIL or SENDER_PASSWORD not set in environment. Skipping send.")
        return {'success': False, 'message': 'Email credentials not configured'}

    try:
        msg = MIMEMultipart('alternative')
        msg['From'] = f"MediCore AI <{SENDER_EMAIL}>"
        msg['Reply-To'] = SENDER_EMAIL
        msg['To'] = to_email
        msg['Subject'] = subject

        msg.attach(MIMEText(body, 'plain'))
        if html_body:
            msg.attach(MIMEText(html_body, 'html'))

        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls()
        server.login(SENDER_EMAIL, SENDER_PASSWORD)
        server.sendmail(SENDER_EMAIL, to_email, msg.as_string())
        server.quit()

        print(f"[EMAIL SENT]")
        print(f"To: {to_email}")
        print(f"Subject: {subject}")
        print("-" * 50)

        return {'success': True, 'message': 'Email sent successfully'}

    except Exception as e:
        print(f"[EMAIL ERROR] Email sending failed: {type(e).__name__}")
        return {'success': False, 'message': f'Email failed: {type(e).__name__}'}

def send_notification_email(email_data):
    if not email_data.get('requires_email', False):
        return {'success': True, 'message': 'No email required'}

    recipient = email_data.get('email_to', '').strip()
    if not recipient:
        print("[EMAIL ERROR] No recipient address provided. Skipping send.")
        return {'success': False, 'message': 'No recipient email address'}

    return send_email(
        recipient,
        email_data.get('email_subject', 'Hospital Notification'),
        email_data.get('email_body', 'Notification from MediCore AI'),
        email_data.get('email_html_body')         
    )