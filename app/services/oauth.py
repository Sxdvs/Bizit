import base64
import logging
import re
from hashlib import sha256
from urllib.parse import urlencode, urlsplit

import httpx

from app import config

PROVIDERS = ('yandex', 'vk')
AUTHORIZE = {'yandex': 'https://oauth.yandex.ru/authorize', 'vk': 'https://id.vk.ru/authorize'}
SCOPES = {'yandex': 'login:info login:email', 'vk': 'email'}
ALIAS_SUFFIX = '@oauth.bizit.invalid'
TTL = 600


def origin():
    value = config.OAUTH_PUBLIC_ORIGIN
    try:
        parts = urlsplit(value)
        valid = (
            parts.hostname and not parts.username and not parts.password
            and not parts.path and not parts.query and not parts.fragment
            and (parts.scheme == 'https' and config.COOKIE_SECURE or
                 parts.scheme == 'http' and parts.hostname in {'localhost', '127.0.0.1'}
                 and config.APP_ENV == 'development' and not config.COOKIE_SECURE)
        )
        return value if valid else ''
    except ValueError:
        return ''


def client_id(provider):
    return {'yandex': config.YANDEX_CLIENT_ID, 'vk': config.VK_CLIENT_ID}.get(provider, '')


def enabled():
    return [provider for provider in PROVIDERS if client_id(provider)] if origin() and not config.BIZIT_LOCAL_DEMO else []


def callback_uri(provider):
    return origin() + f'/api/auth/oauth/{provider}/callback'


def authorize_url(provider, state, verifier):
    challenge = base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip('=')
    params = {
        'response_type': 'code', 'client_id': client_id(provider), 'redirect_uri': callback_uri(provider),
        'scope': SCOPES[provider], 'state': state, 'code_challenge': challenge,
        'code_challenge_method': 'S256' if provider == 'yandex' else 's256',
    }
    return AUTHORIZE[provider] + '?' + urlencode(params)


def json_object(response):
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict) or data.get('error'):
        raise ValueError('Invalid OAuth response')
    return data


def profile(provider, code, verifier, state, device_id):
    common = {'grant_type': 'authorization_code', 'code': code,
              'client_id': client_id(provider), 'code_verifier': verifier}
    with httpx.Client(timeout=8, follow_redirects=False) as http:
        if provider == 'yandex':
            if config.YANDEX_CLIENT_SECRET:
                common['client_secret'] = config.YANDEX_CLIENT_SECRET
            token = json_object(http.post('https://oauth.yandex.ru/token', data=common))['access_token']
            if not isinstance(token, str) or not token:
                raise ValueError('Missing access token')
            user = json_object(http.get('https://login.yandex.ru/info', params={'format': 'json'},
                                        headers={'Authorization': 'OAuth ' + token}))
            sub = user['id']
            name, email = user.get('real_name') or user.get('display_name'), user.get('default_email')
        else:
            query = {key: value for key, value in common.items() if key != 'code'}
            query.update(device_id=device_id, state=state, redirect_uri=callback_uri(provider))
            token = json_object(http.post('https://id.vk.ru/oauth2/auth', params=query, data={'code': code}))
            if token.get('state', state) != state:
                raise ValueError('Unexpected VK state')
            access = token['access_token']
            if not isinstance(access, str) or not access:
                raise ValueError('Missing access token')
            user = json_object(http.post('https://id.vk.ru/oauth2/user_info',
                                         params={'client_id': client_id(provider)}, data={'access_token': access}))['user']
            sub = user['user_id']
            if token.get('user_id') is not None and str(token['user_id']) != str(sub):
                raise ValueError('Unexpected VK user')
            name = ' '.join(x for x in (user.get('first_name'), user.get('last_name')) if isinstance(x, str))
            email = user.get('email')
    if type(sub) not in (str, int) or not re.fullmatch(r'[A-Za-z0-9_-]{1,120}', str(sub)):
        raise ValueError('Invalid OAuth subject')
    name = (name.strip()[:100] if isinstance(name, str) else '') or ('Яндекс ID' if provider == 'yandex' else 'VK ID')
    email = email.strip().casefold() if isinstance(email, str) else ''
    if len(email) > 254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email) or email.endswith(ALIAS_SUFFIX):
        email = ''
    return str(sub), name, email


class CallbackLogFilter(logging.Filter):
    def filter(self, record):
        args = record.args
        if isinstance(args, tuple) and len(args) == 5 and isinstance(args[2], str):
            path = args[2].split('?', 1)[0]
            if path in {f'/api/auth/oauth/{p}/callback' for p in PROVIDERS}:
                record.args = (*args[:2], path, *args[3:])
        return True
