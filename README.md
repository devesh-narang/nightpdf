---
title: NightPDF
emoji: 🌙
colorFrom: indigo
colorTo: purple
sdk: docker
app_port: 7860
pinned: false
short_description: Real dark mode for PDFs, code highlighting and PDF tools
---

# NightPDF

A website that turns any PDF into a **real dark mode**: hue-preserving, still vector, text still selectable.
Code and pseudocode are re-coloured like VS Code. It also does the everyday PDF jobs:

| Tool | What it does |
|---|---|
| **Dark Mode** | OKLCH lightness flip, diagrams keep their colours, photos left alone, code highlighted (6 themes), live before/after slider |
| **Remove Watermark** | Finds stamped/rotated/transparent text, watermark layers, `/Watermark` artifacts and overlay images; you tick what to remove. Copyright and licence notices are never removed |
| PDF to Word | `.docx` via pdf2docx |
| Office to PDF | Word / PowerPoint / Excel / ODF / RTF via LibreOffice (needs LibreOffice on the server; included in the Docker image) |
| PDF to JPG / PNG | Every page as an image (zip), 96 / 150 / 300 dpi |
| Images to PDF | Any number of images, fit-to-image or A4 pages, reorderable |
| Merge, Split | Reorderable merge; split by ranges (`1-3, 4-10, 11-`) or every page |
| Compress | Re-encodes large images, never returns a bigger file |
| Rotate, Protect, Unlock | Page selection, AES-256 passwords |
| PDF to Text | Plain text, page by page |

Files are kept only in a temp folder on the server and deleted after `FILE_TTL_MIN` minutes (default 60).

## Run it on your computer

```powershell
pip install -r requirements.txt
python -m uvicorn server:app --port 8000
```

Then open http://localhost:8000. The command-line converter still works:

```powershell
python -m darkpdf notes.pdf slides.pdf -o out/ --theme Dracula
python -m darkpdf big.pdf --pages 10-40 --no-code --bg "#1E1E1E"
```

## Put it on the internet

The repo is a single Docker image (`Dockerfile`), so it runs on any host that runs containers.

### Option A: Hugging Face Spaces (free, recommended)
Free CPU Spaces have 2 vCPU and 16 GB RAM, which is plenty, and you get an HTTPS URL like
`https://<you>-nightpdf.hf.space`.

1. Make a free account at huggingface.co, then **New Space** → name `nightpdf` → SDK **Docker** → *Blank* → Create.
2. Push this folder to the Space. Fonts and test PDFs go through Git LFS (Hugging Face rejects plain binary
   files; `.gitattributes` already marks them, and Git for Windows ships LFS):
   ```powershell
   git init
   git lfs install
   git remote add space https://huggingface.co/spaces/<you>/nightpdf
   git add .
   git commit -m "NightPDF"
   git push space HEAD:main
   ```
   When git asks for a password, paste a Hugging Face **access token** with *write* permission
   (Settings → Access Tokens).
3. The Space builds the image (about 5–8 minutes the first time, because of LibreOffice) and then goes live.
   The YAML block at the top of this README is the Space config (`sdk: docker`, `app_port: 7860`).

Free Spaces go to sleep after 48 h without visitors and wake on the next visit (about 30 s).

### Option B: Render / Railway / Fly.io
Create a new **Web Service from a Git repo** (push this folder to GitHub first), choose **Docker**, and set the
port to `7860` (Render and Railway also pass `$PORT`, which the image respects). The free plans have
512 MB RAM, so set `WORKERS=1` and `MAX_UPLOAD_MB=30`; big textbooks may still run out of memory there.

### Option C: Your own VPS
```bash
docker build -t nightpdf .
docker run -d --restart unless-stopped -p 80:7860 nightpdf
```
Put Caddy or nginx in front for HTTPS.

### Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `MAX_UPLOAD_MB` | 100 | Largest file accepted |
| `FILE_TTL_MIN` | 60 | Minutes before uploads and results are deleted |
| `WORKERS` | 2 | Parallel conversion processes (each ~200–400 MB on big files) |
| `JOBS_PER_HOUR` | 60 | Conversions per IP per hour |
| `DATA_DIR` | system temp | Where uploads and results live |

Build with `--build-arg WITH_OFFICE=0` for a much smaller image without Office → PDF (the tool card then
shows "Needs LibreOffice").

## How the dark mode works

* **Colour transform, not an invert.** Every colour operator in every page, form XObject, pattern and shading
  (including ICC/Lab/Indexed/Separation/DeviceN spaces) is rewritten through a hue-preserving lightness flip in
  OKLCH. White becomes the page background, black becomes soft gray, saturated mid-tones keep their lightness,
  and coloured text is lifted so it stays readable.
* **Images.** Each image is classified as diagram, photo or already dark. Diagrams get the same transform
  (images with a soft mask are un-premultiplied first, gray "paper" backgrounds are normalised); photos are left
  alone or dimmed, and logos have their white border knocked out.
* **Code.** Monospace runs, shaded boxes and code-looking lines (C/C++/Java/Python/JS and CLRS pseudocode)
  are detected, the original glyphs are removed (text only), and each token is redrawn in place in the
  chosen theme with the bundled DejaVu fonts.

## Layout

```
server.py               FastAPI app (uploads, previews, jobs, cleanup, rate limit)
worker.py               work run in a process pool (PyMuPDF is not thread-safe)
static/                 the website (index.html, style.css, app.js - no build step)
darkpdf/convert.py      dark-mode pipeline          darkpdf/content.py   content-stream rewriter
darkpdf/color.py        OKLCH mapper                darkpdf/images.py    image heuristics
darkpdf/code_detect.py  code detection              darkpdf/render.py    redraw, raster fallback
darkpdf/watermark.py    watermark scan/remove       darkpdf/tools.py     Word/images/merge/split/...
tests/                  make_test_pdfs.py, run_all.py, verify.py
```

## Tests

```powershell
python tests/make_test_pdfs.py
python tests/run_all.py mytag      # before/after PNGs in tests/out/mytag
python tests/verify.py mytag       # text completeness, page size, links, outline
```

## Known limits

* Inline images and Type 3 fonts are not recoloured; mesh shadings keep their colours.
* Code detection is heuristic. Use the language selector or switch highlighting off to override.
* PDF to Word quality depends on the PDF: scanned pages come out as pictures.
* Remove watermarks only from documents you own or have permission to edit.
