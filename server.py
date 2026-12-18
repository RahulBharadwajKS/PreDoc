import asyncio, hashlib, json, os, urllib.parse, urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import edge_tts

VOICES = {"kn": "kn-IN-SapnaNeural", "hi": "hi-IN-SwaraNeural", "en": "en-IN-NeerjaNeural"}
ALLOWED = ["chest_pain","left_arm","sweating","breathlessness","fever","heavy_bleeding","unconscious",
           "slurred_speech","seizure","vomiting","cough","headache","cold","diabetes","hypertension",
           "pregnancy","abdominal_pain","burns","poisoning","head_injury","diarrhea"]
SYS = ("You read a patient's answer to a hospital intake question, in Kannada, Hindi or English. "
       "Return only JSON like {\"keys\":[...]} listing which of these are present and not negated: "
       + ", ".join(ALLOWED) + ". Negated or absent items must be left out. No other text.")

# Injected into the page: swaps keyword scan for LLM extraction, falls back if the call fails.
INJECT = """<script>
const _commit=commit,_scan=scan;
scan=function(t){return(S.llm&&S.llm.keys)?S.llm.keys:_scan(t)};
commit=async function(text){
 try{const r=await fetch("/extract",{method:"POST",body:JSON.stringify({text:text})});S.llm=await r.json()}catch(e){S.llm=null}
 _commit(text);S.llm=null};
let _warmBusy=false;const _w={};
async function warm(){if(!srv||_warmBusy||_w[lang])return;_w[lang]=1;_warmBusy=true;const p=L[lang];
 for(const t of [p.consent,...SLOTS.map(s=>p.q[s]),p.done,p.alert]){
  try{await fetch("/tts?lang="+lang+"&text="+encodeURIComponent(t))}catch(e){}}
 _warmBusy=false}
const _rl=renderLangs;renderLangs=function(){_rl();warm()};
warm();
</script>"""

CACHE = {}
os.makedirs("tts_cache", exist_ok=True)

async def synth(text, voice):
    if (text, voice) in CACHE:
        return CACHE[(text, voice)]
    path = os.path.join("tts_cache", hashlib.sha1((voice + "|" + text).encode()).hexdigest() + ".mp3")
    if os.path.exists(path):
        CACHE[(text, voice)] = open(path, "rb").read()
        return CACHE[(text, voice)]
    data = b""
    async for c in edge_tts.Communicate(text, voice, rate="-10%").stream():
        if c["type"] == "audio":
            data += c["data"]
    if not data:
        raise RuntimeError("no audio returned")
    open(path, "wb").write(data)
    CACHE[(text, voice)] = data
    return data

def extract(text):
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return {}
    body = json.dumps({"model": "claude-haiku-5-5", "max_tokens": 120, "system": SYS,
                       "messages": [{"role": "user", "content": text}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", body,
        {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        out = json.load(r)["content"][0]["text"]
    keys = json.loads(out[out.index("{"):out.rindex("}") + 1]).get("keys", [])
    return {"keys": [k for k in keys if k in ALLOWED]}

class H(SimpleHTTPRequestHandler):
    def _send(self, code, ctype, data):
        self.send_response(code); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if ctype == "audio/mpeg":
            self.send_header("Cache-Control", "public, max-age=86400")
        self.end_headers(); self.wfile.write(data)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/tts":
            q = urllib.parse.parse_qs(u.query)
            a = None
            for _ in range(2):
                try:
                    a = asyncio.run(synth(q.get("text", [""])[0][:500], VOICES.get(q.get("lang", ["en"])[0], VOICES["en"])))
                    break
                except Exception as e:
                    print("TTS error:", e)
            if a is None:
                self.send_error(500)
            else:
                self._send(200, "audio/mpeg", a)
        elif u.path == "/predoc-demo.html":
            h = open("predoc-demo.html", encoding="utf-8").read().replace("</body>", INJECT + "</body>")
            self._send(200, "text/html; charset=utf-8", h.encode())
        else:
            super().do_GET()

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            res = extract(json.loads(self.rfile.read(n))["text"][:500])
        except Exception as e:
            print("Extract error:", e); res = {}
        self._send(200, "application/json", json.dumps(res).encode())

if __name__ == "__main__":
    print("PreDOC server on http://localhost:8000/predoc-demo.html")
    ThreadingHTTPServer(("", 8000), H).serve_forever()
