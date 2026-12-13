"""Public organisation metadata, never evidence of account ownership or capability."""
import re
from urllib.parse import urljoin, urlsplit
from io import BytesIO
import httpx
from PIL import Image, ImageOps
from app import config
from app.services import provider_site as site


def valid_inn(value):
    if not re.fullmatch(r'[0-9]{10}|[0-9]{12}', value or '') or len(set(value)) == 1:
        return False
    n = list(map(int, value))
    def check(weights): return sum(a*b for a,b in zip(n, weights)) % 11 % 10
    return (check([2,4,10,3,5,9,4,6,8]) == n[9] if len(n)==10 else
            check([7,2,4,10,3,5,9,4,6,8]) == n[10] and check([3,7,2,4,10,3,5,9,4,6,8]) == n[11])


def clean(value, size=160):
    return ' '.join(value.split())[:size] if isinstance(value,str) else ''


class CompanyMetadata(site.Metadata):
    def __init__(self):
        super().__init__(); self.description=''; self.region_text=[]; self.ignored=0; self.icons=[]; self.region_tags=[]
    def handle_starttag(self, tag, attributes):
        attrs=dict(attributes)
        super().handle_starttag(tag, attributes)
        if tag in ('script','style','template','noscript'): self.ignored+=1
        if tag in ('header','footer'): self.region_tags.append(tag)
        if tag=='meta' and (attrs.get('property') or attrs.get('name')) in ('description','og:description'):
            self.description=self.description or clean(attrs.get('content'),500)
        if tag=='link' and any(x in (attrs.get('rel') or '').lower().split() for x in ('icon','apple-touch-icon')) and attrs.get('href'):
            self.icons.append(attrs['href'])
    def handle_endtag(self,tag):
        super().handle_endtag(tag)
        if tag in ('script','style','template','noscript'): self.ignored=max(0,self.ignored-1)
        if tag in self.region_tags: self.region_tags.remove(tag)
    def handle_data(self,text):
        if self.ignored: return
        super().handle_data(text)
        if self.region_tags and len(self.region_text)<400: self.region_text.append(clean(text,500))


def website(url):
    canonical,_,raw=site.fetch(url,site.HTML_LIMIT,{'text/html','application/xhtml+xml'})
    try: html=raw.decode('utf-8-sig')
    except UnicodeDecodeError: html=raw.decode('windows-1251',errors='replace')
    p=CompanyMetadata(); p.feed(html)
    region=' '.join(p.region_text)
    inns=list(dict.fromkeys(x for x in re.findall(r'(?i)ИНН\s*[:№]?\s*(\d{12}|\d{10})(?!\d)',region) if valid_inn(x)))
    legal=re.search(r'(?i)\b(?:ООО|АО|ПАО|ЗАО|ОАО)\s*[«"]([^»"]{2,150})[»"]',region)
    if legal: p.names.setdefault('region_name',legal.group(0))
    name=next((p.names[k] for k in ('og:site_name','application-name','region_name','logo_alt','og:title') if p.names.get(k)),p.title)
    fields={'website_url':canonical,'company':clean(name),'description':p.description}
    if legal: fields['legal_name']=clean(legal.group(0),300)
    if len(inns)==1: fields['inn']=inns[0]
    ogrns=list(dict.fromkeys(re.findall(r'(?i)ОГРН(?:ИП)?\s*[:№]?\s*(\d{15}|\d{13})(?!\d)',region)))
    if len(ogrns)==1: fields['ogrn']=ogrns[0]
    # Only public HTTPS, all redirects DNS-pinned by the existing downloader. Raster only.
    logo=None
    for ref in list(dict.fromkeys(x for x in [p.logo,*p.icons,p.icon,'/favicon.ico'] if x))[:3]:
        try:
            _,mime,data=site.fetch(urljoin(canonical,ref),site.LOGO_LIMIT,{'image/png','image/jpeg','image/webp','image/x-icon','image/vnd.microsoft.icon'})
            if mime in ('image/x-icon','image/vnd.microsoft.icon'):
                with Image.open(BytesIO(data),formats=['ICO']) as image:
                    if image.width*image.height>1000000: continue
                    out=BytesIO(); ImageOps.contain(image.convert('RGBA'),(256,256)).save(out,format='WEBP'); logo=out.getvalue()
            else: logo=site.avatars.normalize(data,mime)
            break
        except (ValueError,OSError): continue
    return {k:v for k,v in fields.items() if v},logo


def dadata(inn):
    if not config.DADATA_API_KEY: return {}
    with httpx.Client(timeout=6,follow_redirects=False,trust_env=False) as client:
        with client.stream('POST','https://suggestions.dadata.ru/suggestions/api/4_1/rs/findById/party',
                           headers={'Authorization':'Token '+config.DADATA_API_KEY,'Accept':'application/json'},json={'query':inn,'count':5}) as r:
            r.raise_for_status(); data=bytearray()
            for chunk in r.iter_bytes():
                data.extend(chunk)
                if len(data)>512*1024: raise ValueError('Ответ реестра слишком большой')
    import json
    rows=json.loads(data).get('suggestions',[])
    candidates=[x for x in rows if (x.get('data') or {}).get('inn')==inn]
    if not candidates: return {}
    main=[x for x in candidates if x['data'].get('branch_type')=='MAIN']
    if len(main)!=1 and len(candidates)!=1: return {}
    x=(main or candidates)[0]; d=x['data']; name=d.get('name') or {}; addr=d.get('address') or {}; state=d.get('state') or {}
    return {k:v for k,v in {'inn':inn,'company':clean(name.get('short_with_opf') or x.get('value')), 'legal_name':clean(name.get('full_with_opf'),300),
        'ogrn':clean(d.get('ogrn'),15),'kpp':clean(d.get('kpp'),9),'address':clean(addr.get('value'),300),'okved':clean(d.get('okved'),20),'status':clean(state.get('status'),30)}.items() if v}

