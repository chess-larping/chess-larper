import os
import sys
from urllib.parse import parse_qsl, urlencode

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "dx"))

from server import create_app, hosted_options  # noqa: E402

flask_app = create_app(hosted_options())


def app(environ, start_response):
    q = parse_qsl(environ.get("QUERY_STRING", ""), keep_blank_values=True)
    path = next((v for k, v in q if k == "__path"), None)
    if path is not None:   # Vercel's rewrite of /api/<path>: give Flask the original address
        here = environ.get("PATH_INFO", "")
        if not here.startswith("/api/") or here in ("/api/index", "/api/index.py"):
            environ["PATH_INFO"] = "/api/" + path
        environ["QUERY_STRING"] = urlencode([(k, v) for k, v in q if k != "__path"])
    return flask_app(environ, start_response)
