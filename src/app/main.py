"""FastAPI entrypoint for the reference agent app.

Run (Databricks App): defined in app.yaml ->
    uvicorn app.main:app --host 0.0.0.0 --port 8000
Run (local dev):
    uv run uvicorn app.main:app --reload
"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from app import db
from app.agent import run_turn, LLM_ENDPOINT

app = FastAPI(title="Databricks Agent App Reference")
_LAKEBASE_OK = db.init()


class ChatRequest(BaseModel):
    session_id: str = "default"
    message: str


class ChatResponse(BaseModel):
    reply: str
    memory: str  # "lakebase" or "in-process" — visible proof of where state lives


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "llm_endpoint": LLM_ENDPOINT,
            "memory": "lakebase" if _LAKEBASE_OK else "in-process"}


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    history = db.load_history(req.session_id)
    reply = run_turn(req.message, history)
    db.append(req.session_id, "user", req.message)
    db.append(req.session_id, "assistant", reply)
    return ChatResponse(reply=reply, memory="lakebase" if _LAKEBASE_OK else "in-process")


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return """
<!doctype html><html><head><meta charset="utf-8"><title>Agent App Reference</title>
<style>body{font-family:system-ui;max-width:640px;margin:3rem auto;padding:0 1rem}
#log{border:1px solid #ccc;border-radius:8px;padding:1rem;min-height:200px;white-space:pre-wrap}
input{width:80%;padding:.5rem}button{padding:.5rem 1rem}</style></head>
<body><h2>Databricks Agent App Reference</h2>
<p>uv-locked · Lakebase-backed · MLflow-traced · one-bundle deploy</p>
<div id="log"></div><p><input id="m" placeholder="Ask something..."/>
<button onclick="send()">Send</button></p>
<script>
async function send(){const m=document.getElementById('m').value;if(!m)return;
const log=document.getElementById('log');log.textContent+="You: "+m+"\\n";
document.getElementById('m').value='';
const r=await fetch('/chat',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify({session_id:'web',message:m})});const j=await r.json();
log.textContent+="Agent: "+j.reply+"  ["+j.memory+"]\\n\\n";}
</script></body></html>
"""
