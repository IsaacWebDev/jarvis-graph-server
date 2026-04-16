# Deploy JARVIS Graph Server to Cloud

## Option 1: Render (Recommended - Free & Easy)

1. **Create account:** https://render.com
2. **Create New Web Service**
3. **Connect Git repo** or use manual deploy
4. **Settings:**
   - Name: `jarvis-graph-server`
   - Region: Frankfurt (closest to you)
   - Branch: main
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `python jarvis-graph-server.py`
   - Plan: Free

5. **Environment Variables:**
   - `ANTHROPIC_API_KEY` = `sk-ant-api03-TTJ6P...` (from openclaw.json)

6. **Deploy!**

You'll get a URL like: `https://jarvis-graph-server.onrender.com`

---

## Option 2: Railway

1. **Create account:** https://railway.app
2. **New Project → Deploy from GitHub** or Empty Service
3. **Settings:**
   - Add `ANTHROPIC_API_KEY` environment variable
   - Railway auto-detects Python and uses Procfile

4. **Deploy!**

You'll get a URL like: `https://jarvis-graph-server.up.railway.app`

---

## After Deployment

### Update Vercel Dashboard

Add environment variable to dashboard:

```bash
cd C:\Users\isaac\.openclaw\workspace\jarvis-dashboard
vercel env add VITE_WS_URL
```

Enter value: `wss://jarvis-graph-server.onrender.com` (or Railway URL)

Then redeploy:

```bash
vercel --prod
```

---

## Test

Visit your dashboard: https://jarvis-dashboard-nu.vercel.app

Should connect to cloud server and show live graph!
