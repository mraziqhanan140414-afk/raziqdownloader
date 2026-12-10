"""All Tools Downloader - by Raziq"""
import os, re, shutil, tempfile, threading, time, uuid
from urllib.parse import urljoin, urlparse

import imageio_ffmpeg
import requests
import yt_dlp
from flask import Flask, jsonify, request, send_file

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024

# Hanya domain ini yang diterima, supaya server tidak bisa disalahgunakan
ALLOWED = (
    "youtube.com", "youtu.be", "tiktok.com", "instagram.com", "facebook.com",
    "fb.watch", "twitter.com", "x.com", "pinterest.com", "pin.it",
    "soundcloud.com", "vimeo.com", "dailymotion.com", "dai.ly", "reddit.com",
)
SHORT_LINKS = ("pin.it", "fb.watch")
QUALITIES = {"best", "1080", "720", "480", "360", "mp3"}
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
MAX_BYTES = int(os.environ.get("MAX_MB", "500")) * 1024 * 1024
MAX_ACTIVE = int(os.environ.get("MAX_ACTIVE", "3"))
KEEP_SECONDS = 15 * 60
ROOT = os.path.join(tempfile.gettempdir(), "raziq_dl")
jobs, lock = {}, threading.Lock()


def allowed(url):
    p = urlparse(url)
    host = (p.hostname or "").lower()
    return p.scheme in ("http", "https") and any(host == d or host.endswith("." + d) for d in ALLOWED)


def clean_url(raw):
    match = re.search(r"https?://\S+", str(raw or ""))  # ambil link dari teks "share"
    url = match.group(0) if match else ""
    if not allowed(url):
        raise ValueError("Link tidak valid atau platform belum didukung.")
    for _ in range(4):
        if (urlparse(url).hostname or "").lower() not in SHORT_LINKS and "url_shortener" not in url:
            break
        r = requests.get(url, allow_redirects=False, timeout=10, stream=True)
        r.close()
        nxt = urljoin(url, r.headers.get("Location", ""))
        if nxt == url or not allowed(nxt):
            break
        url = nxt
    return url


def base_opts():
    opts = {
        "quiet": True, "no_warnings": True, "noplaylist": True, "no_color": True,
        "playlist_items": "1", "socket_timeout": 20, "ffmpeg_location": FFMPEG,
        "allowed_extractors": ["default", "-generic"],
    }
    # Opsional: file cookies.txt untuk konten yang butuh login
    if os.path.exists("cookies.txt"):
        opts["cookiefile"] = "cookies.txt"
    return opts


def friendly(err):
    text = str(err).lower()
    if any(k in text for k in ("login", "private", "sign in", "cookies")):
        return "Konten ini privat atau butuh login / verifikasi."
    if "unsupported url" in text:
        return "Link ini belum didukung. Pakai link langsung ke postingan videonya."
    if any(k in text for k in ("unavailable", "not found", "404", "removed")):
        return "Konten tidak ditemukan atau sudah dihapus."
    if "no video" in text:
        return "Tidak ada video di link ini (foto belum didukung)."
    return "Gagal memproses link. Coba lagi, atau hubungi admin."


def first_entry(info):
    if info and info.get("entries") is not None:
        entries = [e for e in info["entries"] if e]
        if not entries:
            raise ValueError("no video")
        return entries[0]
    return info


@app.get("/")
def home():
    return send_file(os.path.join(app.root_path, "index.html"))


@app.post("/api/info")
def info():
    try:
        url = clean_url((request.get_json(silent=True) or {}).get("url"))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    except requests.RequestException:
        return jsonify(error="Link pendek tidak bisa dibuka."), 400
    try:
        with yt_dlp.YoutubeDL(base_opts()) as ydl:
            data = first_entry(ydl.extract_info(url, download=False))
    except Exception as e:
        app.logger.warning("info: %s", e)
        return jsonify(error=friendly(e)), 422
    heights = [f.get("height") or 0 for f in data.get("formats") or [] if f.get("vcodec") != "none"]
    top = max(heights, default=0)
    audio_only = bool(data.get("formats")) and all(f.get("vcodec") == "none" for f in data["formats"])
    options = [] if audio_only else ["best"] + [q for q in ("1080", "720", "480", "360") if top >= int(q)]
    return jsonify(
        url=url, title=data.get("title") or "Tanpa judul", thumbnail=data.get("thumbnail"),
        duration=data.get("duration"), uploader=data.get("uploader") or data.get("channel"),
        platform=data.get("extractor_key"), options=options + ["mp3"],
    )


def run_job(job_id, url, quality):
    job = jobs[job_id]

    def hook(d):
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            done = d.get("downloaded_bytes", 0)
            if max(done, total or 0) > MAX_BYTES:
                job["too_big"] = True
                raise yt_dlp.utils.DownloadCancelled()
            if total:
                job["progress"] = min(95, int(done / total * 95))
        elif d["status"] == "finished":
            job["status"] = "processing"

    opts = base_opts()
    opts.update(outtmpl=os.path.join(job["dir"], "%(title).80B [%(id).40B].%(ext)s"),
                progress_hooks=[hook], max_filesize=MAX_BYTES)
    if quality == "mp3":
        opts.update(format="bestaudio/best", postprocessors=[
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}])
    else:
        limit = "" if quality == "best" else f"[height<=?{quality}]"
        opts.update(
            format=f"bv*{limit}+ba/b{limit}/b",
            format_sort=["vcodec:h264", "res", "acodec:aac"],  # supaya bisa diputar di HP
            merge_output_format="mp4",
        )
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.extract_info(url, download=True)
        files = [os.path.join(job["dir"], f) for f in os.listdir(job["dir"])
                 if not f.endswith((".part", ".ytdl"))]
        if not files:
            raise ValueError("file kosong")
        job.update(file=max(files, key=os.path.getsize), status="done", progress=100)
    except BaseException as e:
        app.logger.warning("download: %s", e)
        msg = f"File lebih besar dari {MAX_BYTES >> 20} MB." if job.get("too_big") else friendly(e)
        job.update(status="error", error=msg)
    job["time"] = time.time()


def cleanup():
    now = time.time()
    for job_id, job in list(jobs.items()):
        if job["status"] in ("done", "error") and now - job["time"] > KEEP_SECONDS:
            shutil.rmtree(job["dir"], ignore_errors=True)
            jobs.pop(job_id, None)


@app.post("/api/download")
def download():
    body = request.get_json(silent=True) or {}
    quality = str(body.get("quality", "best"))
    if quality not in QUALITIES:
        return jsonify(error="Kualitas tidak dikenal."), 400
    try:
        url = clean_url(body.get("url"))
    except (ValueError, requests.RequestException):
        return jsonify(error="Link tidak valid."), 400
    with lock:
        cleanup()
        if sum(j["status"] in ("downloading", "processing") for j in jobs.values()) >= MAX_ACTIVE:
            return jsonify(error="Server sedang sibuk, coba sebentar lagi."), 429
        job_id = uuid.uuid4().hex
        folder = os.path.join(ROOT, job_id)
        os.makedirs(folder)
        jobs[job_id] = {"status": "downloading", "progress": 0, "dir": folder, "time": time.time()}
    threading.Thread(target=run_job, args=(job_id, url, quality), daemon=True).start()
    return jsonify(id=job_id)


@app.get("/api/status/<job_id>")
def status(job_id):
    job = jobs.get(job_id)
    if not job:
        return jsonify(error="Proses tidak ditemukan, ulangi download."), 404
    return jsonify(status=job["status"], progress=job["progress"], error=job.get("error"))


@app.get("/api/file/<job_id>")
def file(job_id):
    job = jobs.get(job_id)
    if not job or job["status"] != "done":
        return jsonify(error="File belum siap atau sudah kedaluwarsa."), 404
    return send_file(job["file"], as_attachment=True)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), threaded=True)
