# XFetch

A fast, clean X / Twitter video & GIF downloader that saves public posts as real MP4 files—ready to share on WhatsApp.

- **Backend:** Python FastAPI + `yt-dlp` (JSON dump metadata resolver) + `httpx` streaming MP4 proxy (`backend/`)
- **Frontend:** Next.js (App Router) + TypeScript + Tailwind CSS (`frontend/`)

---

## 1. Run Locally

### Backend (`http://127.0.0.1:8000`)

```bash
cd xfetch/backend
python -m venv .venv
```

Activate the virtual environment:
- **Windows (PowerShell):** `.\.venv\Scripts\Activate.ps1`
- **macOS / Linux:** `source .venv/bin/activate`

Install dependencies and start the server:

```bash
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Verify health:

```bash
curl http://127.0.0.1:8000/health
```

### Frontend (`http://localhost:3000`)

Create `xfetch/frontend/.env.local`:

```env
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000
```

Install dependencies and start the dev server:

```bash
cd xfetch/frontend
npm install
npm run dev
```

---

## 2. Deploy Backend on Oracle Cloud Always Free (Ubuntu VM)

1. SSH into your Ubuntu VM and install Docker Engine + Docker Compose plugin if not already installed.
2. Clone the repo and go to `xfetch/backend`:

```bash
git clone <your-repo-url>
cd <repo-folder>/xfetch/backend
```

3. Set your allowed frontend origin (your Vercel URL) and start the container:

```bash
export ALLOWED_ORIGINS="https://your-domain.vercel.app"
docker compose up -d --build
```

*(You can also save `ALLOWED_ORIGINS=https://your-domain.vercel.app` in a `.env` file next to `docker-compose.yml` so restarts keep it automatically.)*

4. Check status and health:

```bash
docker compose ps
curl http://127.0.0.1:8000/health
```

### Firewall & HTTPS Reminder

- **Direct HTTP (quick test):** Open TCP port `8000` in both your **Oracle Cloud VCN Security List / Ingress Rules** and the VM firewall (e.g. `sudo ufw allow 8000/tcp` or `iptables`).
- **Production HTTPS (recommended for Vercel):** Because Vercel serves your frontend over `https://`, browsers will block requests to a plain `http://` backend (mixed content). Put **Caddy** or **Nginx** in front of `127.0.0.1:8000` with a domain pointed at your VM (Caddy provisions free Let's Encrypt HTTPS automatically), and open ports `80` and `443`.

Example `Caddyfile`:

```caddyfile
api.your-domain.com {
    reverse_proxy 127.0.0.1:8000
}
```

---

## 3. Deploy Frontend on Vercel

1. Push the repository to GitHub.
2. Import the repo in Vercel and set **Root Directory** to `xfetch/frontend`.
3. Add the environment variable:

```env
NEXT_PUBLIC_API_BASE_URL=https://api.your-domain.com
```

4. Click **Deploy**.
5. Copy the live Vercel URL and set it as `ALLOWED_ORIGINS` on the backend VM, then restart:

```bash
cd xfetch/backend
ALLOWED_ORIGINS="https://your-domain.vercel.app" docker compose up -d
```

*(Multiple comma-separated origins are supported, e.g. `https://your-domain.vercel.app,http://localhost:3000`.)*

---

## 4. Keep `yt-dlp` Up to Date

If X changes its site layout and video resolving stops working, rebuild without cache to pull the latest `yt-dlp` release:

```bash
cd xfetch/backend
docker compose build --no-cache && docker compose up -d
```
