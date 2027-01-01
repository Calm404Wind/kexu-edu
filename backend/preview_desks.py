"""Optional local workstations and passive request timings for the trial portal."""
import time
from fastapi.responses import HTMLResponse


def desk_links(hosts):
    links = ''.join(
        f'<a href="http://{host}:8793/" target="_blank" rel="noopener">工作站 {i:03}</a>'
        for i, host in enumerate(hosts, 1)
    )
    return HTMLResponse(
        '<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><title>課序 · 本機工作站</title>'
        '<style>body{font:16px system-ui;margin:4vw;color:#172849;background:#f6f8fc}'
        'nav{display:grid;grid-template-columns:repeat(auto-fill,minmax(145px,1fr));gap:12px}'
        'a{padding:14px;background:white;border-radius:8px;color:#2453bf}</style>'
        '<h1>課序 · 本機工作站</h1><p>各工作站獨立登入，共用本機試用資料。只使用虛構資料，用畢請登出。</p>'
        f'<nav>{links}</nav></html>'
    )


class DeskTimings:
    """Write only desk number, route template, status and timing. No request data."""

    def __init__(self, app, hosts):
        self.app = app
        self.desks = {f'{host}:8793'.encode(): i for i, host in enumerate(hosts, 1)}
        self.active = 0

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or not scope['path'].startswith(('/api/', '/assets/')):
            return await self.app(scope, receive, send)
        desk = self.desks.get(dict(scope['headers']).get(b'host'))
        if not desk:
            return await self.app(scope, receive, send)
        status = 0
        async def observe(message):
            nonlocal status
            if message['type'] == 'http.response.start':
                status = message['status']
            await send(message)
        asset = scope['path'].startswith('/assets/')
        if not asset:
            self.active += 1
        concurrent = self.active
        start = time.perf_counter()
        try:
            await self.app(scope, receive, observe)
        finally:
            if not asset:
                self.active -= 1
            ms = round((time.perf_counter() - start) * 1000, 1)
            route = getattr(scope.get('route'), 'path', '-')
            kind = 'ASSET' if asset else 'DESK'
            print(f'{kind} {time.time():.3f} {desk} {scope["method"]} {route} {status} {ms} {concurrent}', flush=True)
