import http from 'node:http';
import { readFile } from 'node:fs/promises';

const api = new URL(process.env.API_CENTRAL_URL || 'http://localhost:8080');
const files = new Map([
  ['/', ['index.html', 'text/html']],
  ['/style.css', ['style.css', 'text/css']],
  ['/app.js', ['app.js', 'text/javascript']]
]);

http.createServer(async (req, res) => {
  const path = req.url.split('?')[0];
  try {
    if (files.has(path) && req.method === 'GET') {
      const [name, type] = files.get(path);
      const content = await readFile(new URL('./' + name, import.meta.url));
      res.writeHead(200, { 'Content-Type': type + '; charset=utf-8' }).end(content);
      return;
    }
    const action = path === '/api/action' && req.method === 'POST';
    if (!action && !([
    '/api/stations',
    '/api/operators',
    '/api/events',
    '/api/errors'
    ].includes(path) && req.method === 'GET')) {
      res.writeHead(404).end();
      return;
    }
    let body;
    if (action) {
      const chunks = [];
      let size = 0;
      for await (const chunk of req) {
        size += chunk.length;
        if (size > 8192) { res.writeHead(413).end(); return; }
        chunks.push(chunk);
      }
      body = Buffer.concat(chunks);
    }
    const upstream = await fetch(new URL(path, api), {
      method: req.method, headers: { 'Content-Type': 'application/json' },
      body, signal: AbortSignal.timeout(6000)
    });
    const data = await upstream.text();
    res.writeHead(upstream.status, {
      'Content-Type': upstream.headers.get('content-type') || 'application/json',
      'Cache-Control': 'no-store'
    }).end(data);
  } catch {
    res.writeHead(502, { 'Content-Type': 'application/json' })
       .end(JSON.stringify({msg:'No se pudo contactar con API_Central.'}));
  }
}).listen(Number(process.env.PORT || 3000), '0.0.0.0');
