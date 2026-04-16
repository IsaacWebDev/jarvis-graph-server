#!/usr/bin/env python3
"""
JARVIS KNOWLEDGE GRAPH WEBSOCKET SERVER
Real-time graph updates for dashboard visualization

Architecture:
  1. WebSocket server on PORT (Railway) or 5556 (local) → Dashboard updates
  2. HTTP endpoint on PORT+1 or 5555 → Voice system posts interactions
  3. Broadcasts graph changes to all connected clients

Usage:
  python jarvis-graph-server.py
"""

import asyncio
import websockets
import json
import threading
import os
from datetime import datetime
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler
from jarvis_memory_graph import JarvisMemoryGraph

# Port configuration
WS_PORT = int(os.environ.get('PORT', 5556))
HTTP_PORT = int(os.environ.get('HTTP_PORT', 5555))

# ============================================================================
#  STATE
# ============================================================================
graph = JarvisMemoryGraph()
connected_clients = set()
update_queue = asyncio.Queue()

# ============================================================================
#  HTTP SERVER (for voice system to post interactions)
# ============================================================================
class GraphHTTPHandler(BaseHTTPRequestHandler):
    """Handle HTTP POST from voice system"""
    
    def log_message(self, format, *args):
        """Suppress default logging"""
        pass
    
    def _set_cors_headers(self):
        """Set CORS headers for cross-origin requests"""
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
    
    def do_OPTIONS(self):
        """Handle preflight CORS requests"""
        self.send_response(200)
        self._set_cors_headers()
        self.end_headers()
    
    def do_POST(self):
        """Handle POST /add_interaction"""
        if self.path == '/add_interaction':
            content_length = int(self.headers['Content-Length'])
            body = self.rfile.read(content_length)
            
            try:
                data = json.loads(body.decode('utf-8'))
                user_text = data.get('text', '')
                assistant_response = data.get('response', '')
                
                # Process interaction
                result = graph.process_interaction(user_text, assistant_response)
                
                # Queue update for WebSocket broadcast
                asyncio.run_coroutine_threadsafe(
                    update_queue.put({
                        'type': 'interaction',
                        'result': result,
                        'graph': graph.get_graph_data()
                    }),
                    asyncio.get_event_loop()
                )
                
                # Respond
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({
                    'status': 'success',
                    'result': result
                }).encode('utf-8'))
                
                print(f"[HTTP] Processed interaction: {result}")
                
            except Exception as e:
                print(f"[HTTP ERROR] {e}")
                self.send_response(500)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({
                    'status': 'error',
                    'error': str(e)
                }).encode('utf-8'))
        
        elif self.path == '/graph':
            # Return current graph state
            try:
                graph_data = graph.get_graph_data()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps(graph_data).encode('utf-8'))
            except Exception as e:
                print(f"[HTTP ERROR] {e}")
                self.send_response(500)
                self.end_headers()
        
        else:
            self.send_response(404)
            self.end_headers()
    
    def do_GET(self):
        """Handle GET requests"""
        if self.path == '/health':
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({
                'status': 'healthy',
                'connected_clients': len(connected_clients),
                'timestamp': datetime.now().isoformat()
            }).encode('utf-8'))
        
        elif self.path == '/summary':
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain')
            self.end_headers()
            self.wfile.write(graph.get_summary().encode('utf-8'))
        
        else:
            self.send_response(404)
            self.end_headers()

def run_http_server():
    """Run HTTP server in background thread"""
    server = HTTPServer(('0.0.0.0', HTTP_PORT), GraphHTTPHandler)
    print(f"[HTTP] Server listening on http://0.0.0.0:{HTTP_PORT}")
    server.serve_forever()

# ============================================================================
#  WEBSOCKET SERVER (for dashboard real-time updates)
# ============================================================================
async def websocket_handler(websocket):
    """Handle WebSocket connection from dashboard"""
    connected_clients.add(websocket)
    print(f"[WS] Client connected (total: {len(connected_clients)})")
    
    try:
        # Send initial graph state
        initial_data = {
            'type': 'init',
            'graph': graph.get_graph_data(),
            'summary': graph.get_summary()
        }
        await websocket.send(json.dumps(initial_data))
        
        # Keep connection alive and handle incoming messages
        async for message in websocket:
            try:
                data = json.loads(message)
                
                # Handle client requests
                if data.get('action') == 'refresh':
                    await websocket.send(json.dumps({
                        'type': 'update',
                        'graph': graph.get_graph_data()
                    }))
                
                elif data.get('action') == 'query':
                    query = data.get('query', '')
                    results = graph.search_memories(query=query, limit=10)
                    await websocket.send(json.dumps({
                        'type': 'query_result',
                        'results': results
                    }))
            
            except json.JSONDecodeError:
                print(f"[WS] Invalid JSON from client")
    
    except websockets.exceptions.ConnectionClosed:
        print(f"[WS] Client disconnected")
    
    finally:
        connected_clients.remove(websocket)

async def broadcast_updates():
    """Broadcast updates to all connected clients"""
    while True:
        try:
            # Wait for update from HTTP server
            update = await update_queue.get()
            
            if connected_clients:
                # Broadcast to all clients
                message = json.dumps(update)
                await asyncio.gather(
                    *[client.send(message) for client in connected_clients],
                    return_exceptions=True
                )
                print(f"[WS] Broadcasted update to {len(connected_clients)} clients")
        
        except Exception as e:
            print(f"[WS ERROR] Broadcast failed: {e}")
            await asyncio.sleep(1)

async def main():
    """Main async loop"""
    # Start HTTP server in background thread
    http_thread = threading.Thread(target=run_http_server, daemon=True)
    http_thread.start()
    
    # Start WebSocket server
    host = '0.0.0.0'  # Listen on all interfaces for Railway
    print(f"[WS] Starting WebSocket server on ws://{host}:{WS_PORT}")
    print(f"[HTTP] Starting HTTP server on http://{host}:{HTTP_PORT}")
    
    async with websockets.serve(websocket_handler, host, WS_PORT):
        # Run broadcast task
        await broadcast_updates()

# ============================================================================
#  ENTRY POINT
# ============================================================================
if __name__ == "__main__":
    print("\n" + "="*60)
    print("JARVIS KNOWLEDGE GRAPH SERVER")
    print("="*60)
    print("\nEndpoints:")
    print("  HTTP:      http://localhost:5555")
    print("  WebSocket: ws://localhost:5556")
    print("\nRoutes:")
    print("  POST   /add_interaction  → Add voice interaction")
    print("  GET    /graph           → Get current graph")
    print("  GET    /health          → Health check")
    print("  GET    /summary         → Text summary")
    print("\nWebSocket Messages:")
    print("  → init: Initial graph state")
    print("  → update: Graph updates")
    print("  ← refresh: Request graph refresh")
    print("  ← query: Search memories")
    print("\nReady! Waiting for connections...\n")
    
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n[SHUTDOWN] Closing connections...")
        graph.close()
