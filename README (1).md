# All Tools Downloader — by Raziq

## Jalankan di komputer (Windows)
1. Pasang Python 3.10+ dari python.org, centang "Add Python to PATH".
2. Ekstrak zip, klik dua kali `start.bat`.
3. Buka http://localhost:5000

Mac/Linux: `sh start.sh`

## Online-kan (Render, gratis)
1. Buat repository di github.com, upload semua file ini.
2. Di render.com: New > Web Service > pilih repository itu.
3. Language: Docker, Instance Type: Free, lalu Deploy.

Netlify dan GitHub Pages tidak bisa karena hanya untuk halaman statis.

## Catatan
- Platform sering berubah. Kalau mendadak gagal: `pip install -U "yt-dlp[default]"`.
- Konten privat/butuh login: taruh `cookies.txt` di folder ini, HANYA untuk pemakaian pribadi
  (jangan dipasang di server publik, dan jangan di-upload ke GitHub).
- Foto dan slideshow belum didukung.
- Batas ukuran file 500 MB (ubah lewat variabel `MAX_MB`).
- Unduh hanya konten milikmu atau yang diizinkan pemiliknya.

Ada bug? WhatsApp admin: 081291027700
