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

### Option A: Render (free)
`render.yaml` in this repo is a Render Blueprint, so there is nothing to configure by hand.

1. Sign up at render.com with your GitHub account.
2. **New → Blueprint** → pick this repository → **Apply**.
3. The first build takes about 5–10 minutes (LibreOffice is large). After that, every push to `main` redeploys.

The free plan has 512 MB RAM, so the Blueprint runs one conversion at a time and caps uploads at 50 MB. Free
services sleep after 15 minutes without visitors; the next visit wakes them in about a minute.

### Option B: Hugging Face Spaces, Railway, Fly.io
Any host that builds a `Dockerfile` works. The image listens on `$PORT` (default 7860). Docker Spaces on
Hugging Face need a PRO subscription.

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
