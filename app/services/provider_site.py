"""Read public HTTPS metadata using a verified connection pinned to public DNS results."""
from html.parser import HTMLParser
from http.client import HTTPSConnection, HTTPException
from ipaddress import ip_address
import socket
import ssl
from time import monotonic
from urllib.parse import urljoin, urlsplit, urlunsplit

from app.services import avatars

HTML_LIMIT = 384 * 1024
LOGO_LIMIT = 1024 * 1024
REDIRECTS = {301, 302, 303, 307, 308}


class SiteError(ValueError):
    pass


def destination(url):
    try:
        parts = urlsplit(url)
        hostname = parts.hostname.encode('idna').decode('ascii') if parts.hostname else ''
        if (len(url) > 2048 or parts.scheme != 'https' or not hostname or parts.username or parts.password
                or parts.port not in (443, None) or any(ch.isspace() or ch == '\\' for ch in url)):
            raise ValueError()
        host_header = f'[{hostname}]' if ':' in hostname else hostname
        target = urlunsplit(('', '', parts.path or '/', parts.query, ''))
        return hostname, host_header, target
    except (ValueError, UnicodeError) as error:
        raise SiteError('Укажите публичный HTTPS-адрес сайта.') from error


def public_address(hostname):
    try:
        addresses = [ip_address(item[4][0]) for item in socket.getaddrinfo(
            hostname, 443, type=socket.SOCK_STREAM,
        )]
    except (OSError, ValueError) as error:
        raise SiteError('Домен сайта не найден.') from error
    if not addresses or any(
        not address.is_global or address.is_multicast or getattr(address, 'is_site_local', False)
        for address in addresses
    ):
        raise SiteError('Сайт должен иметь публичный сетевой адрес.')
    return str(next((address for address in addresses if address.version == 4), addresses[0]))


class PinnedHTTPS(HTTPSConnection):
    def __init__(self, hostname, address):
        self.address = address
        super().__init__(hostname, 443, timeout=4, context=ssl.create_default_context())

    def connect(self):
        raw = socket.create_connection((self.address, self.port), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except OSError:
            raw.close()
            raise


def fetch(url, limit, allowed_types):
    for _ in range(3):
        host, header, target = destination(url)
        address = public_address(host)
        connection = PinnedHTTPS(host, address)
        try:
            connection.request('GET', target, headers={
                'Host': header, 'Accept-Encoding': 'identity', 'User-Agent': 'BizIT profile preview',
            })
            response = connection.getresponse()
            redirect = response.getheader('Location')
            if response.status in REDIRECTS and redirect:
                url = urljoin(url, redirect)
                continue
            mime = (response.getheader('Content-Type') or '').split(';', 1)[0].strip().lower()
            encoding = (response.getheader('Content-Encoding') or 'identity').lower()
            if response.status != 200 or mime not in allowed_types or encoding != 'identity':
                raise SiteError('Сайт не отдал доступное содержимое.')
            data = bytearray()
            expires = monotonic() + 6
            while chunk := response.read1(min(64 * 1024, limit + 1 - len(data))):
                data.extend(chunk)
                if len(data) > limit:
                    raise SiteError('Файл сайта превышает лимит размера.')
                if monotonic() > expires:
                    raise SiteError('Сайт слишком медленно отдаёт данные.')
            parsed = urlsplit(url)
            return urlunsplit(('https', header, parsed.path or '/', parsed.query, '')), mime, bytes(data)
        except (OSError, HTTPException, UnicodeError) as error:
            raise SiteError('Не удалось получить данные с сайта.') from error
        finally:
            connection.close()
    raise SiteError('Сайт перенаправляет слишком много раз.')


class Metadata(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.names = {}
        self.title = ''
        self.in_title = False
        self.region = None
        self.logo = None
        self.icon = None
        self.company_element = None
        self.company_text = ''

    def handle_starttag(self, tag, attributes):
        attrs = {key: value or '' for key, value in attributes}
        if tag in ('header', 'footer'):
            self.region = tag
        if tag == 'title':
            self.in_title = True
        if self.region and tag in ('a','div','p','span','strong') and (
            attrs.get('itemprop') == 'name' or 'company-name' in attrs.get('class', '').split()
        ) and self.company_element is None:
            self.company_element = tag
            self.company_text = ''
        if tag == 'meta':
            field = attrs.get('property') or attrs.get('name')
            if field in ('og:site_name', 'application-name', 'og:title') and attrs.get('content'):
                self.names.setdefault(field, attrs['content'])
            if field == 'og:logo' and attrs.get('content'):
                self.logo = self.logo or attrs['content']
        if tag == 'img' and attrs.get('src') and (
            'logo' in attrs.get('itemprop', '').lower()
            or (self.region and 'logo' in ' '.join(attrs.get(key, '') for key in ('class', 'id', 'alt')).lower())
        ):
            self.logo = self.logo or attrs['src']
            if attrs.get('alt') and attrs['alt'].casefold().strip() not in ('logo', 'логотип'):
                self.names.setdefault('logo_alt', attrs['alt'])
        if tag == 'link' and 'icon' in attrs.get('rel', '').lower().split() and attrs.get('href'):
            self.icon = self.icon or attrs['href']

    def handle_endtag(self, tag):
        if tag == self.region:
            self.region = None
        if tag == 'title':
            self.in_title = False
        if tag == self.company_element:
            if self.company_text.strip():
                self.names.setdefault('region_name', self.company_text)
            self.company_element = None

    def handle_data(self, text):
        if self.in_title and len(self.title) < 512:
            self.title += text[:512]
        if self.company_element and len(self.company_text) < 512:
            self.company_text += text[:512]


def preview(url):
    canonical, _, html = fetch(url, HTML_LIMIT, {'text/html', 'application/xhtml+xml'})
    parser = Metadata()
    try:
        text = html.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = html.decode('windows-1251', errors='replace')
    parser.feed(text)
    company = next((parser.names[key] for key in ('og:site_name','application-name','region_name','logo_alt','og:title')
                    if parser.names.get(key)), parser.title)
    company = ' '.join(company.split())[:160] or None
    logo = None
    if parser.logo or parser.icon:
        try:
            _, mime, pixels = fetch(urljoin(canonical, parser.logo or parser.icon), LOGO_LIMIT, avatars.FORMATS)
            logo = avatars.normalize(pixels, mime)
        except ValueError:
            pass
    return canonical, company, logo
