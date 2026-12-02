from http.server import BaseHTTPRequestHandler
import asyncio
import json
import sys
import os

# Добавляем корневую папку в путь, чтобы import bot_app работал
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot_app import bot, dp, init_db

class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            length = int(self.headers.get('Content-Length', 0))
            body = self.rfile.read(length)
            update_dict = json.loads(body)

            init_db()
            asyncio.run(dp.feed_raw_update(bot, update_dict))

            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'OK')
        except Exception as e:
            self.send_response(500)
            self.end_headers()
            self.wfile.write(f"Error: {e}".encode())

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'Cosmic Casino Bot is alive')


