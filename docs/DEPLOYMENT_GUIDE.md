# Landr – Production Deployment Guide

## 1. GitHub Preparation
1. Verify local `main` is clean and review commits (`git status -sb`).
2. Push to GitHub:
   ```powershell
   git push origin main
   ```

## 2. Neon PostgreSQL Setup
1. Use your Neon project (`falling-forest-42956040`, branch `production`).
2. Obtain both connection strings from the Neon Console:
   - **Pooled**: `DATABASE_URL` (for FastAPI & LangGraph checkpointer)
   - **Direct (unpooled)**: `DATABASE_URL_UNPOOLED` (for Alembic migrations)
3. Run migrations from your local machine (or a one-off release job) before starting traffic:
   ```powershell
   .\.venv\Scripts\alembic.exe upgrade head
   ```
   Expected head: `e4f5a6b7c8d9`.

## 3. Render Backend Deployment (Docker)
1. Connect your GitHub repository to **Render** using [`render.yaml`](../render.yaml) (`runtime: docker`, `dockerfilePath: ./Dockerfile`).
2. Configure environment variables in the Render Dashboard:
   - `APP_ENV=production`
   - `ALLOW_DEV_AUTH_BYPASS=false`
   - `DATABASE_URL=<pooled Neon URL>`
   - `DATABASE_URL_UNPOOLED=<direct Neon URL>`
   - `GEMINI_API_KEY=<your Gemini API key>`
   - `GEMINI_MODEL=gemini-3.5-flash-lite`
   - `JWT_SECRET_KEY=<generated or 32+ char secret>`
   - `ALLOWED_ORIGINS=["https://<your-vercel-domain>.vercel.app"]`
3. Verify health check: `GET https://<your-render-backend>.onrender.com/api/v1/health` returns `200 OK`.

## 4. Vercel Frontend Deployment (Next.js)
1. Import the repository in **Vercel** with Root Directory set to `frontend`.
2. Set Environment Variable:
   - `NEXT_PUBLIC_API_URL=https://<your-render-backend>.onrender.com/api/v1`
3. Deploy and verify `https://<your-vercel-domain>.vercel.app` loads and connects to the Render backend.

## 5. Troubleshooting
- **CORS errors**: Ensure `ALLOWED_ORIGINS` on Render includes the exact Vercel `https://` origin.
- **401 Unauthorized**: Ensure `JWT_SECRET_KEY` is set on Render and a valid Bearer JWT is provided.
- **Tectonic first-run**: The Docker image includes Tectonic 0.15.0; the first compilation downloads its TeX bundle into `/home/appuser/.cache/Tectonic`.
