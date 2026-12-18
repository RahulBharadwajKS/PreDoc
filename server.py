"""PreDOC demo server: serves the HTML and a /tts endpoint with clear Indian neural voices.
Run:  pip install edge-tts   then   python server.py
Open: http://localhost:8000/predoc-demo.html
"""
import asyncio
import urllib.parse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import edge_tts

VOICES = {
    "kn": "kn-IN-SapnaNeural",   # Kannada (female); male option: kn-IN-GaganNeural
    "hi": "hi-IN-SwaraNeural",   # Hindi (female); male option: hi-IN-MadhurNeural
    "en": "en-IN-NeerjaNeural",  # Indian English (female); male option: en-IN-PrabhatNeural
}


async def synth(text, voice):
    comm = edge_tts.Communicate(text, voice, rate="-10%")
    data = b""
    async for chunk in comm.stream():
        if chunk["type"] == "audio":
            data += chunk["data"]
    return data


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        if url.path != "/tts":
            return super().do_GET()
        q = urllib.parse.parse_qs(url.query)
        lang = q.get("lang", ["en"])[0]
        text = q.get("text", [""])[0][:500]
        try:
            audio = asyncio.run(synth(text, VOICES.get(lang, VOICES["en"])))
        except Exception as e:  # no internet, blocked, etc.
            print("TTS error:", e)
            self.send_error(500, "TTS failed")
            return
        self.send_response(200)
        self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Content-Length", str(len(audio)))
        self.end_headers()
        self.wfile.write(audio)


if __name__ == "__main__":
    print("PreDOC server on http://localhost:8000/predoc-demo.html")
    ThreadingHTTPServer(("", 8000), Handler).serve_forever()
