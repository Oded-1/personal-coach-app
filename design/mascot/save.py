import http.server, os
D=os.path.dirname(os.path.abspath(__file__))
class H(http.server.SimpleHTTPRequestHandler):
    def __init__(s,*a): super().__init__(*a,directory=D)
    def do_POST(s):
        open(os.path.join(D,os.path.basename(s.path)),"wb").write(s.rfile.read(int(s.headers["content-length"]))); s.send_response(200); s.end_headers()
    def log_message(s,*a): pass
http.server.HTTPServer(("127.0.0.1",8022),H).serve_forever()
