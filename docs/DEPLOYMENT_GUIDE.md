# Landr – Deployment & Operations Guide

## 1. Local Setup
- **Python**: 3.11+ (`D:\Altrosyn - JD Parser\JD Parser\.venv`)
- **Node.js**: 20+ (`D:\Altrosyn - JD Parser\JD Parser\frontend`)
- **Database**: Neon PostgreSQL (`DATABASE_URL` pooled, `DATABASE_URL_UNPOOLED` direct)

### Backend Installation & Startup
From `D:\Altrosyn - JD Parser\JD Parser`:
```powershell
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -c "import asyncio, uvicorn; asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy()); uvicorn.run('app.main:app', host='127.0.0.1', port=8000)"
```

### Frontend Installation & Startup
From `D:\Altrosyn - JD Parser\JD Parser\frontend`:
```powershell
npm ci
npm run dev
```

## 2. Required Environment Variables
### Backend (`.env` / Render)
- `DATABASE_URL`: Pooled Neon PostgreSQL connection string.
- `DATABASE_URL_UNPOOLED`: Direct Neon PostgreSQL connection string for Alembic migrations.
- `GEMINI_API_KEY`: Google Gemini API key.
- `GEMINI_MODEL`: `gemini-3.5-flash-lite`
- `JWT_SECRET_KEY`: Cryptographically random secret (`generateValue: true` on Render).
- `APP_ENV`: `local` (dev) or `production` (Render).
- `ALLOW_DEV_AUTH_BYPASS`: `false` in production.
- `ALLOWED_ORIGINS`: JSON list of allowed frontend origins (e.g., `["https://your-app.vercel.app"]`).

### Frontend (`frontend/.env.example` / Vercel)
- `NEXT_PUBLIC_API_URL`: Backend API base URL ending in `/api/v1`.

## 3. Database Migration Procedure
From `D:\Altrosyn - JD Parser\JD Parser`:
```powershell
.\.venv\Scripts\alembic.exe upgrade head
```
Never run destructive migrations or `Base.metadata.create_all()` in production.

## 4. Docker Build & Local Execution
From `D:\Altrosyn - JD Parser\JD Parser`:
```powershell
docker build -t landr-backend:predeployment .
docker run --rm -p 8000:8000 -e APP_ENV=local -e JWT_SECRET_KEY=local-test-secret landr-backend:predeployment
```

## 5. Render Backend Deployment
1. Push `main` to GitHub (`https://github.com/sbkxd/Job-Desription-Parser`).
2. Create a Web Service on Render from `render.yaml` (Docker runtime, `/api/v1/health`).
3. Configure `DATABASE_URL`, `DATABASE_URL_UNPOOLED`, `GEMINI_API_KEY`, and `ALLOWED_ORIGINS` in the Render dashboard.

## 6. Vercel Frontend Deployment
1. Import the GitHub repository in Vercel with Root Directory set to `frontend`.
2. Set `NEXT_PUBLIC_API_URL=https://<your-render-backend>.onrender.com/api/v1`.
3. Deploy and copy the resulting Vercel URL into Render's `ALLOWED_ORIGINS`.

## 7. Common Errors & Fixes
- **Windows `ProactorEventLoop` with `psycopg_pool`**: Start Uvicorn with `WindowsSelectorEventLoopPolicy()` set before `uvicorn.run()`.
- **Tectonic first-run timeout**: Allow up to 120s on the very first TeX bundle download; subsequent compilations take ~1–2s.
