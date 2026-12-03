"""NightPDF web server.   Run:  uvicorn server:app --port 8000
Environment: DATA_DIR, MAX_UPLOAD_MB (100), FILE_TTL_MIN (60), WORKERS (2),
JOBS_PER_HOUR (60), PORT (for Docker)."""
from __future__ import annotations

import asyncio
import collections
import json
import os
import shutil
import tempfile
import time
import uuid
from concurrent.futures import ProcessPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import worker
from darkpdf import tools
from darkpdf.themes import PRESETS

HERE = Path(__file__).parent
DATA = Path(os.environ.get("DATA_DIR", os.path.join(tempfile.gettempdir(), "nightpdf")))
UPLOADS, JOBS = DATA / "uploads", DATA / "jobs"
MAX_MB = int(os.environ.get("MAX_UPLOAD_MB", 100))
TTL = int(os.environ.get("FILE_TTL_MIN", 60)) * 60
WORKERS = int(os.environ.get("WORKERS", 2))
JOBS_PER_HOUR = int(os.environ.get("JOBS_PER_HOUR", 60))

PDF_TOOLS = {"dark", "watermark", "pdf2word", "pdf2img", "merge", "split", "compress", "rotate", "protect",
             "unlock", "pdf2text"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}
OFFICE_EXT = {".doc", ".docx", ".odt", ".rtf", ".ppt", ".pptx", ".odp", ".xls", ".xlsx", ".ods", ".txt"}
TOOL_INPUT = {**{t: "pdf" for t in PDF_TOOLS}, "img2pdf": "image", "office2pdf": "office"}

files: dict[str, dict] = {}
jobs: dict[str, dict] = {}
hits: dict[str, collections.deque] = collections.defaultdict(collections.deque)
pool: ProcessPoolExecutor | None = None


def _limit(ip: str, kind: str, per_hour: int):
    q = hits[kind + ip]
    now = time.time()
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= per_hour:
        raise HTTPException(429, "Too many requests - please try again later.")
    q.append(now)


async def _janitor():
    while True:
        await asyncio.sleep(300)
        cutoff = time.time() - TTL
        for fid, meta in list(files.items()):
            if meta["created"] < cutoff:
                Path(meta["path"]).unlink(missing_ok=True)
                files.pop(fid, None)
        for jid, j in list(jobs.items()):
            if j["created"] < cutoff and j["status"] != "running":
                shutil.rmtree(JOBS / jid, ignore_errors=True)
                jobs.pop(jid, None)


@asynccontextmanager
async def lifespan(app):
    global pool
    shutil.rmtree(DATA, ignore_errors=True)
    UPLOADS.mkdir(parents=True, exist_ok=True)
    JOBS.mkdir(parents=True, exist_ok=True)
    pool = ProcessPoolExecutor(max_workers=WORKERS)
    task = asyncio.create_task(_janitor())
    yield
    task.cancel()
    pool.shutdown(cancel_futures=True)


app = FastAPI(title="NightPDF", lifespan=lifespan, docs_url=None, redoc_url=None)


async def _run(fn, *args):
    return await asyncio.get_running_loop().run_in_executor(pool, fn, *args)


def _ip(req: Request):
    return (req.headers.get("x-forwarded-for", "").split(",")[0].strip() or (req.client.host if req.client else "?"))


# ----------------------------------------------------------------------------
@app.get("/api/capabilities")
def capabilities():
    return {"office": tools.soffice_path() is not None, "max_mb": MAX_MB, "ttl_min": TTL // 60,
            "themes": [{"name": t.name, "page_bg": t.page_bg, "code_bg": t.code_bg, "fg": t.fg,
                        "swatch": [t.keyword, t.type, t.function, t.string, t.number]} for t in PRESETS.values()]}


@app.post("/api/upload")
async def upload(request: Request, upload: list[UploadFile] = File(...)):
    _limit(_ip(request), "up", 300)
    out = []
    for uf in upload:
        name = os.path.basename(uf.filename or "file")
        ext = os.path.splitext(name)[1].lower()
        fid = uuid.uuid4().hex
        path = UPLOADS / (fid + (ext if ext in IMAGE_EXT | OFFICE_EXT | {".pdf"} else ".bin"))
        size = 0
        with open(path, "wb") as f:
            while chunk := await uf.read(1 << 20):
                size += len(chunk)
                if size > MAX_MB * 1024 * 1024:
                    f.close()
                    path.unlink(missing_ok=True)
                    raise HTTPException(413, f"{name} is larger than {MAX_MB} MB.")
                f.write(chunk)
        with open(path, "rb") as f:
            head = f.read(1024)
        if b"%PDF" in head:
            kind = "pdf"
        elif ext in IMAGE_EXT:
            kind = "image"
        elif ext in OFFICE_EXT:
            kind = "office"
        else:
            path.unlink(missing_ok=True)
            raise HTTPException(415, f"{name}: unsupported file type.")
        meta = {"id": fid, "name": name, "size": size, "kind": kind, "path": str(path), "created": time.time(),
                "pages": 0, "encrypted": False}
        if kind == "pdf":
            info = await _run(worker.inspect, str(path))
            if info.get("error"):
                path.unlink(missing_ok=True)
                raise HTTPException(422, f"{name} is not a readable PDF.")
            meta.update(pages=info["pages"], encrypted=info["encrypted"])
        files[fid] = meta
        out.append({k: v for k, v in meta.items() if k != "path"})
    return out


class PasswordIn(BaseModel):
    file_id: str
    password: str = ""


@app.post("/api/password")
async def password(body: PasswordIn):
    meta = _file(body.file_id)
    res = await _run(worker.check_password, meta["path"], body.password)
    if not res["ok"]:
        raise HTTPException(403, "Wrong password.")
    meta["pages"] = res["pages"]
    return res


class PreviewIn(BaseModel):
    file_id: str
    page: int = 0
    tool: str = "dark"
    options: dict = {}
    password: str = ""


_preview_cache: "collections.OrderedDict[str, dict]" = collections.OrderedDict()


@app.post("/api/preview")
async def preview(body: PreviewIn, request: Request):
    _limit(_ip(request), "pv", 400)
    meta = _file(body.file_id)
    key = json.dumps([body.file_id, body.page, body.tool, body.options, body.password], sort_keys=True)
    if key in _preview_cache:
        _preview_cache.move_to_end(key)
        return _preview_cache[key]
    try:
        res = await _run(worker.preview, meta["path"], body.page, body.tool, body.options, body.password)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except Exception as e:
        raise HTTPException(500, f"Preview failed: {e}")
    _preview_cache[key] = res
    while len(_preview_cache) > 40:
        _preview_cache.popitem(last=False)
    return res


@app.post("/api/watermark/scan")
async def wm_scan(body: PasswordIn):
    meta = _file(body.file_id)
    try:
        return await _run(worker.scan_watermarks, meta["path"], body.password)
    except PermissionError as e:
        raise HTTPException(403, str(e))


class JobIn(BaseModel):
    tool: str
    file_ids: list[str]
    options: dict = {}
    passwords: dict = {}


@app.post("/api/jobs")
async def create_job(body: JobIn, request: Request):
    _limit(_ip(request), "job", JOBS_PER_HOUR)
    if body.tool not in TOOL_INPUT:
        raise HTTPException(400, "Unknown tool.")
    if not body.file_ids:
        raise HTTPException(400, "Add a file first.")
    want = TOOL_INPUT[body.tool]
    metas = [_file(f) for f in body.file_ids]
    for m in metas:
        if m["kind"] != want:
            raise HTTPException(400, f"{m['name']} is not a {want} file.")
    if body.tool == "office2pdf" and not tools.soffice_path():
        raise HTTPException(501, "Office conversion is not available on this server.")
    jid = uuid.uuid4().hex
    jdir = JOBS / jid
    jdir.mkdir(parents=True)
    inputs = [(m["path"], m["name"], body.passwords.get(m["id"], "")) for m in metas]
    fut = pool.submit(worker.run_job, str(jdir), body.tool, inputs, body.options)
    jobs[jid] = {"status": "running", "created": time.time(), "future": fut, "tool": body.tool}
    return {"job_id": jid}


@app.get("/api/jobs/{jid}")
def job_status(jid: str):
    j = jobs.get(jid)
    if not j:
        raise HTTPException(404, "Job not found (it may have expired).")
    fut = j["future"]
    if j["status"] == "running" and fut.done():
        try:
            j["result"] = fut.result()
            j["status"] = "done"
        except Exception as e:
            j["status"], j["error"] = "error", str(e)
    prog = j.get("last_progress", {"progress": 0.0, "message": "Queued"})
    try:
        prog = json.loads((JOBS / jid / "progress.json").read_text(encoding="utf-8"))
        j["last_progress"] = prog
    except Exception:
        pass
    out = {"status": j["status"], **prog}
    if j["status"] == "done":
        r = j["result"]
        out.update(progress=1.0, name=r["name"], size=r["size"], report=r.get("report", {}))
    if j["status"] == "error":
        out["error"] = j["error"]
    return out


@app.get("/api/jobs/{jid}/download")
def download(jid: str):
    j = jobs.get(jid)
    if not j or j["status"] != "done":
        raise HTTPException(404, "Result not ready or expired.")
    r = j["result"]
    media = {".pdf": "application/pdf", ".zip": "application/zip", ".txt": "text/plain",
             ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
    return FileResponse(r["path"], filename=r["name"], media_type=media.get(os.path.splitext(r["name"])[1],
                                                                          "application/octet-stream"))


@app.delete("/api/files/{fid}")
def delete_file(fid: str):
    meta = files.pop(fid, None)
    if meta:
        Path(meta["path"]).unlink(missing_ok=True)
    return {"ok": True}


def _file(fid):
    meta = files.get(fid)
    if not meta:
        raise HTTPException(404, "File not found - it may have expired. Please upload it again.")
    return meta


@app.exception_handler(HTTPException)
async def http_err(request, exc: HTTPException):
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    return resp


app.mount("/", StaticFiles(directory=HERE / "static", html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
