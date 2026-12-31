"""PW Workspace identity checks using Google's maintained token verifier."""
import re

from src.announcements import AccessError


DOMAIN = 'pw.live'

class GoogleDomainDenied(AccessError):
    pass


def verify_google_token(credential, client_id):
    from google.auth.transport.requests import Request
    from google.oauth2.id_token import verify_oauth2_token

    # Certificate fetches must not hold a Render worker indefinitely.
    def transport(*args, **kwargs):
        kwargs['timeout'] = 8
        return Request()(*args, **kwargs)

    return verify_oauth2_token(credential, transport, audience=client_id)


class GoogleLogin:
    def __init__(self, client_id, admin_emails, verifier=verify_google_token):
        if not re.fullmatch(r'[A-Za-z0-9_-]+\.apps\.googleusercontent\.com', client_id):
            raise ValueError('Configure a Google Web OAuth client ID')
        self.admin_emails = frozenset(email.strip().lower() for email in admin_emails.split(',') if email.strip())
        if not self.admin_emails or any(not self.pw_email(email) for email in self.admin_emails):
            raise ValueError('Configure explicit @pw.live Google administrator emails')
        self.client_id, self.verifier = client_id, verifier

    @staticmethod
    def pw_email(email):
        if not isinstance(email, str):
            return False
        normalized = email.strip().lower()
        return len(normalized) <= 254 and bool(re.fullmatch(r'[^\s@]+@pw\.live', normalized))

    def identity(self, credential):
        if not isinstance(credential, str) or not 20 <= len(credential) <= 16384:
            raise AccessError('Google sign-in was not completed. Please try again.')
        try:
            claims = self.verifier(credential, self.client_id)
        except Exception:
            raise AccessError('Google sign-in could not be verified. Please try again.') from None
        if not isinstance(claims, dict):
            raise AccessError('Google sign-in could not be verified. Please try again.')
        raw_email = claims.get('email')
        email = raw_email.strip().lower() if isinstance(raw_email, str) else ''
        hosted_domain = claims.get('hd')
        if (claims.get('iss') not in ('accounts.google.com', 'https://accounts.google.com')
                or claims.get('aud') != self.client_id
                or claims.get('email_verified') is not True
                or not self.pw_email(email)
                or not isinstance(hosted_domain, str)
                or hosted_domain.strip().lower() != DOMAIN):
            raise GoogleDomainDenied('Only @pw.live Google accounts are allowed to sign in.')
        subject, nonce = claims.get('sub'), claims.get('nonce')
        if (not isinstance(subject, str) or not 1 <= len(subject) <= 255
                or not isinstance(nonce, str) or not 20 <= len(nonce) <= 200):
            raise AccessError('Google sign-in was not completed. Please try again.')
        name = claims.get('name')
        name = name.strip()[:100] if isinstance(name, str) and name.strip() else email[:100]
        return {'subject': subject, 'email': email, 'name': name, 'nonce': nonce,
                'role': 'admin' if email in self.admin_emails else 'agent'}
