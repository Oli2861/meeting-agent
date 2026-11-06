#!/usr/bin/python3
import mimetypes
from http.server import HTTPServer, BaseHTTPRequestHandler


class Server(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            self.path = "/index.html"
        try:
            file_to_open = open(self.path[1:]).read()
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(self.path)[0] or "text/plain")
            print("Serving: " + self.path)
        except:
            file_to_open = "File not found"
            self.send_response(404)
            print("Not found: " + self.path)
        self.end_headers()
        self.wfile.write(bytes(file_to_open, "utf-8"))


httpd = HTTPServer(("localhost", 8080), Server)
httpd.serve_forever()
