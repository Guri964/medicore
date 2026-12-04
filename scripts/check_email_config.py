"""
Check the SMTP configuration in .env and optionally send a REAL test e-mail.

  python scripts/check_email_config.py            # static checks only (no network)
  python scripts/check_email_config.py --send     # send a test e-mail to SENDER_EMAIL itself
  python scripts/check_email_config.py --send --to someone@yourdomain.com

By default the test message goes to the sender's own mailbox so no
unverified third party ever receives test mail. No OTP is generated and no
secret is printed.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common  # noqa: E402,F401  (loads .env, sets sys.path)


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Check SMTP configuration')
    parser.add_argument('--send', action='store_true', help='Send a real test e-mail')
    parser.add_argument('--to', help='Recipient (default: SENDER_EMAIL)')
    args = parser.parse_args()

    from utils.auth_utils import mask_email
    from utils.email_sender import check_email_configuration, get_smtp_config, send_email
    cfg = get_smtp_config()
    print(f'SMTP host     : {cfg["host"]}:{cfg["port"]} ({cfg["security"]}, timeout {cfg["timeout"]}s)')
    print(f'SENDER_EMAIL  : {mask_email(cfg["sender"]) if cfg["sender"] else "(not set)"}')
    print(f'SENDER_PASSWORD: {"set (" + str(len(cfg["password"])) + " chars)" if cfg["password"] else "(not set)"}')
    problems = check_email_configuration()
    for p in problems:
        print(f'  PROBLEM: {p}')
    if not problems:
        print('Static configuration checks passed.')
    if not args.send:
        return
    to = args.to or cfg['sender']
    print(f'Sending REAL test e-mail to {mask_email(to)} ...')
    result = send_email(to, 'MediCore AI - SMTP test',
                        'This is a test message from MediCore AI. SMTP delivery is working.')
    print('RESULT:', 'SUCCESS (check the inbox/spam folder)' if result['success']
          else f'FAILED ({result.get("error_type")}) - see the [EMAIL ERROR] line above')
    sys.exit(0 if result['success'] else 1)


if __name__ == '__main__':
    main()
