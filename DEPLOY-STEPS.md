# 🚀 Render Deployment Guide - Jarvis Graph Server

## Prerequisites
✅ GitHub account connected to Render  
✅ Anthropic API key ready  
✅ GitHub repo pushed (see below)

---

## 📦 Step 1: Push to GitHub (AUTOMATED)

```bash
cd C:\Users\isaac\.openclaw\workspace\jarvis-graph-server
git init
git add .
git commit -m "Initial commit: Jarvis v8 graph server"
gh repo create jarvis-graph-server --public --source=. --remote=origin --push
```

**Expected output:** `✓ Created repository isenior/jarvis-graph-server on GitHub`

---

## 🌐 Step 2: Deploy to Render (5 minutes, manual)

### 2.1 Create Web Service
1. Go to https://dashboard.render.com/
2. Click **"New +"** → **"Web Service"**
3. Click **"Connect GitHub"** (if not already connected)
4. Search for `jarvis-graph-server`
5. Click **"Connect"**

### 2.2 Configure Service
Render auto-detects `render.yaml`, but verify:

| Setting | Value |
|---------|-------|
| **Name** | `jarvis-graph-server` |
| **Region** | `Frankfurt (EU Central)` |
| **Branch** | `main` |
| **Build Command** | `pip install -r requirements.txt` |
| **Start Command** | `python jarvis-graph-server.py` |
| **Plan** | `Free` |

### 2.3 Add Environment Variables
Click **"Advanced"** → **"Add Environment Variable"**:

| Key | Value |
|-----|-------|
| `ANTHROPIC_API_KEY` | `sk-ant-api03-TTJ6P...` (your actual key) |
| `PYTHON_VERSION` | `3.12.0` |

### 2.4 Deploy
1. Click **"Create Web Service"**
2. Wait 3-5 minutes for deployment
3. Watch build logs for success

---

## ✅ Step 3: Verify Deployment

### 3.1 Get Your URLs
Render provides:
- **WebSocket:** `wss://jarvis-graph-server.onrender.com`
- **HTTP API:** `https://jarvis-graph-server.onrender.com`

### 3.2 Test Endpoints
```bash
# Health check
curl https://jarvis-graph-server.onrender.com/health

# Expected: {"status":"healthy","connected_clients":0,"timestamp":"..."}
```

### 3.3 Update Vercel Environment
```bash
# In your Jarvis voice frontend project:
vercel env add GRAPH_SERVER_URL

# When prompted, enter:
https://jarvis-graph-server.onrender.com
```

Or via Vercel dashboard:
1. Go to your project → Settings → Environment Variables
2. Add `GRAPH_SERVER_URL` = `https://jarvis-graph-server.onrender.com`
3. Redeploy frontend

---

## 🔧 Local Testing (Optional)

Before deploying, test locally:

```bash
cd jarvis-graph-server

# Install dependencies
pip install -r requirements.txt

# Set API key (Windows)
set ANTHROPIC_API_KEY=sk-ant-api03-TTJ6P...

# Run server
python jarvis-graph-server.py
```

**Expected output:**
```
============================================================
JARVIS KNOWLEDGE GRAPH SERVER
============================================================

Endpoints:
  HTTP:      http://localhost:5555
  WebSocket: ws://localhost:5556

Routes:
  POST   /add_interaction  → Add voice interaction
  GET    /graph           → Get current graph
  GET    /health          → Health check
  GET    /summary         → Text summary

Ready! Waiting for connections...
```

**Test locally:**
```bash
# Health check
curl http://localhost:5555/health

# Add interaction
curl -X POST http://localhost:5555/add_interaction ^
  -H "Content-Type: application/json" ^
  -d "{\"text\":\"Working on SolvexAI\",\"response\":\"Great!\"}"
```

---

## 📊 Monitoring

### Check Logs
https://dashboard.render.com/web/YOUR-SERVICE/logs

### Common Issues

**❌ Build fails:**
- Check Python version in `render.yaml`
- Verify `requirements.txt` is valid

**❌ Server crashes:**
- Check `ANTHROPIC_API_KEY` is set
- View logs for errors

**❌ WebSocket won't connect:**
- Use `wss://` (not `ws://`) for production
- Check firewall/CORS settings

---

## 🎯 Next Steps

1. ✅ Test health endpoint
2. ✅ Update Vercel with new URL
3. ✅ Test voice interaction → graph update flow
4. ✅ Monitor logs for 24 hours
5. ✅ Set up Render notifications (optional)

---

## 🔄 Updating the Server

```bash
cd jarvis-graph-server

# Make changes to code
git add .
git commit -m "Update: description of changes"
git push

# Render auto-deploys on push (if enabled)
```

---

## 💰 Cost
**Free tier limits:**
- ✅ 750 hours/month (24/7 = ~730 hours)
- ✅ Sleeps after 15min inactivity (wakes on request)
- ⚠️ Cold starts: 30-60 seconds

**Upgrade to paid ($7/month):**
- No sleep
- Always on
- Faster builds

---

## 🆘 Support

**Render Dashboard:** https://dashboard.render.com/  
**Logs:** Click service → Logs tab  
**Docs:** https://render.com/docs/web-services

**Need help?** Check logs first, then ping Isaac.
