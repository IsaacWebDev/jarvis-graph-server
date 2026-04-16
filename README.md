# JARVIS Knowledge Graph Server

WebSocket + HTTP server for v8 knowledge graph backend.

## Files

- `jarvis-graph-server.py` - Main WebSocket/HTTP server
- `jarvis-memory-graph.py` - Graph backend (915 lines)
- `requirements.txt` - Python dependencies
- `Procfile` - Railway/Heroku deployment
- `render.yaml` - Render deployment config
- `DEPLOY.md` - Full deployment guide

## Local Development

```bash
pip install -r requirements.txt
python jarvis-graph-server.py
```

Server runs on:
- WebSocket: `ws://localhost:5556`
- HTTP API: `http://localhost:5555`

## Environment Variables

- `PORT` - WebSocket port (default: 5556)
- `HTTP_PORT` - HTTP API port (default: 5555)
- `ANTHROPIC_API_KEY` - For entity extraction

## API Endpoints

### POST /add_interaction
Add a new conversation to the graph.

```json
{
  "text": "I'm working on SolvexAI",
  "response": "Great! Tell me more."
}
```

### GET /graph
Get full graph data for visualization.

### GET /health
Health check endpoint.

## Deployment

See [DEPLOY.md](./DEPLOY.md) for full deployment instructions.

**Recommended:** Deploy to Render (free tier)
