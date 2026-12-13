"""Measure local BizIT HTTP handlers using synthetic data and a temporary SQLite."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
import os
from urllib.parse import urljoin
import re
from statistics import median, quantiles
from tempfile import TemporaryDirectory
from time import perf_counter

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--paged', action='store_true')
parser.add_argument('--bundle', action='store_true', help='Use the built Vite bundle')
parser.add_argument('--samples', type=int, default=30)
parser.add_argument('--messages', type=int, default=2000)
parser.add_argument('--providers', type=int, default=0)
parser.add_argument('--concurrency', type=int, default=8, help='Concurrent requests in the load check')
parser.add_argument('--load-requests', type=int, default=0)

args = parser.parse_args()
if args.samples < 2 or args.messages < 1 or args.providers < 0 or args.concurrency < 1 or args.load_requests < 0:
    parser.error('Use at least two samples, positive message/concurrency counts and nonnegative providers/load counts.')
with TemporaryDirectory() as folder:
    os.environ.update(DATABASE_URL=f'sqlite:///{folder}/bench.db', APP_ENV='development',
                      POLZA_API_KEY='', AI_SYNTHETIC_ONLY_ACK='false', BIZIT_LOCAL_DEMO='true',
                      COOKIE_SECURE='false', BIZIT_TELEGRAM_RUN_LOCAL='false',
                      BIZIT_FRONTEND_BUNDLE=str(args.bundle).lower())
    from fastapi.testclient import TestClient
    from app.main import app
    from app.db import SessionLocal, engine
    from app import models
    from app.services.auth import COOKIE, digest

    with TestClient(app, headers={'Accept-Encoding':'gzip'}) as client:
        with SessionLocal() as db:
            user = models.User(id='benchmark-user',email='bench@example.test',name='Benchmark',
                               role='customer',password_hash='unused',profile={})
            db.add(user)
            db.flush()
            chat = models.Chat(id='benchmark-chat',owner_id=user.id,kind='diagnostic',title='Benchmark',context={})
            db.add(chat)
            db.flush()
            db.add(models.ChatMember(chat_id=chat.id,user_id=user.id))
            db.add(models.Session(token_hash=digest('benchmark'),user_id=user.id,
                                  expires=models.now()+timedelta(days=1)))
            db.add_all(models.Message(id=f'bench-{i:06}',chat_id=chat.id,author_id=user.id,
                       role='user',text=f'{i}. ' + 'Синтетическое сообщение для локального замера. '*12,
                       created_at=datetime(2026,1,1)+timedelta(seconds=i))
                       for i in range(args.messages))
            if args.providers:
                db.add(models.Project(id='benchmark-project',owner_id=user.id,chat_id=chat.id,status='confirmed',
                                      passport={'skills':['OCR'],'budget_rub':20000,'deadline_days':15}))
                db.add_all(models.User(id=f'provider-{i:06}',email=f'provider-{i}@example.test',
                           name=f'Provider {i}',role='provider',password_hash='unused',
                           profile={'skills':['OCR' if i % 20 == 0 else 'CRM'],
                                    'price_min_rub':1000,'available_days':0,'delivery_days':5})
                           for i in range(args.providers))
            db.commit()
        client.cookies.set(COOKIE,'benchmark')

        def measure(path, method='GET', **request):
            elapsed = []
            for i in range(args.samples+3):
                start = perf_counter()
                with client.stream(method, path, **request) as response:
                    response.raise_for_status()
                    wire = b''.join(response.iter_raw())
                    headers = dict(response.headers)
                if i >= 3:
                    elapsed.append((perf_counter()-start)*1000)
            return {'p50_ms':round(median(elapsed),2),'p95_ms':round(quantiles(elapsed,n=20)[18],2),
                    'wire_bytes':len(wire),'encoding':headers.get('content-encoding','identity'),
                    'cache':headers.get('cache-control')}

        home = client.get('/').text
        assets = re.findall(r'(?:src|href)="(/static/[^"]+)"', home)
        seen = set()
        queue = list(assets)
        while queue:
            path = queue.pop(0)
            if path in seen:
                continue
            seen.add(path)
            if path.partition('?')[0].endswith('.js'):
                source = client.get(path).text
                imports = re.findall(r'''^\s*import\s+[^"']*?\bfrom\s*["'](\.[^"']+)''', source, re.MULTILINE)
                queue.extend(urljoin(path, asset) for asset in imports)
        resources = {path: measure(path) for path in sorted(seen)}
        entry = next(path for path in assets if re.search(r'/app(?:-[^/]+)?\.js(?:\?|$)', path))
        endpoint = '/api/chats/benchmark-chat/messages' + ('?limit=50' if args.paged else '')
        count = len(client.get(endpoint).json()['messages'])
        assert count == (min(args.messages,50) if args.paged else args.messages)
        match_path = '/api/projects/benchmark-project/matches'
        matching = measure(match_path) if args.providers else None
        match_write = measure(match_path, 'POST', headers={'X-BizIT-Request':'1'},
                              json={'version':1,'priority':'balanced'}) if args.providers else None
        load = None
        if args.load_requests:
            def concurrent_request(index):
                path = match_path if args.providers and index % 4 == 0 else endpoint
                start = perf_counter()
                response = client.get(path)
                response.raise_for_status()
                return (perf_counter()-start)*1000

            started = perf_counter()
            with ThreadPoolExecutor(max_workers=args.concurrency) as executor:
                elapsed = list(executor.map(concurrent_request, range(args.load_requests)))
            load = {'requests':len(elapsed), 'concurrency':args.concurrency,
                    'requests_per_second':round(len(elapsed)/(perf_counter()-started),1),
                    'p95_ms':round(quantiles(elapsed,n=20)[18],2) if len(elapsed) > 1 else round(elapsed[0],2),
                    'errors':0}
        print(json.dumps({'matching':matching,'matching_save':match_write,'load':load,
              'fixture_providers':args.providers,'samples':args.samples,'fixture_messages':args.messages,
              'returned_messages':count,'home':measure('/'),'app.js':resources[entry],
              'initial_static_requests':len(resources),
              'initial_static_wire_bytes':sum(r['wire_bytes'] for r in resources.values()),
              'history':measure(endpoint)},ensure_ascii=False,indent=2))
    engine.dispose()
