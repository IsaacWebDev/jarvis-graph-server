"""
Jarvis v8 Knowledge Graph Backend
==================================
Graph-based memory system that extracts entities and builds relationships
from conversations. Uses NetworkX for in-memory graph operations with
JSON persistence, and Anthropic Claude for entity extraction.

Usage:
    from jarvis_memory_graph import JarvisMemoryGraph
    
    graph = JarvisMemoryGraph()
    graph.add_interaction("I'm working on SolvexAI with Amun")
    results = graph.query_memory("SolvexAI")
    graph.save_graph()
"""

import networkx as nx
import json
import os
import re
import sys
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from collections import defaultdict
from typing import Optional

try:
    import anthropic
    HAS_ANTHROPIC_SDK = True
except ImportError:
    HAS_ANTHROPIC_SDK = False

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False


# ─── Configuration ───────────────────────────────────────────────────────────

GRAPH_DIR = Path(os.environ.get(
    "JARVIS_GRAPH_DIR",
    os.path.join(os.path.expanduser("~"), ".openclaw", "workspace", "memory-graph")
))
GRAPH_FILE = GRAPH_DIR / "knowledge_graph.json"
INTERACTIONS_LOG = GRAPH_DIR / "interactions.jsonl"

ENTITY_TYPES = ["person", "place", "topic", "project", "preference", "fact", "organization", "technology", "event", "date"]
RELATIONSHIP_TYPES = [
    "related_to", "mentioned_in", "part_of", "works_on", "works_with",
    "located_in", "created_by", "owns", "uses", "prefers", "knows",
    "founded", "invested_in", "competes_with", "depends_on", "scheduled_for"
]

EXTRACTION_PROMPT = """You are an entity and relationship extractor for a knowledge graph.
Given text from a conversation, extract ALL meaningful entities and their relationships.

Entity types: {entity_types}
Relationship types: {relationship_types}

Rules:
1. Extract EVERY named entity (people, projects, companies, technologies, places, dates, etc.)
2. Infer implicit entities (e.g., "I'm working on X" implies the speaker is an entity)
3. Extract ALL relationships between entities
4. For each entity, include a brief description if inferable from context
5. Normalize names (e.g., "SolvexAI" not "solvex ai")
6. If the speaker says "I" or "my", map to "Isaac" (the user)

Respond ONLY with valid JSON in this exact format:
{{
    "entities": [
        {{
            "name": "EntityName",
            "type": "person|place|topic|project|preference|fact|organization|technology|event|date",
            "description": "Brief description if available",
            "aliases": ["alternative names if any"]
        }}
    ],
    "relationships": [
        {{
            "source": "EntityName1",
            "target": "EntityName2",
            "type": "relationship_type",
            "context": "Brief context for this relationship"
        }}
    ]
}}

Text to analyze:
{text}"""


# ─── Entity Extraction ──────────────────────────────────────────────────────

def _extract_with_anthropic_sdk(text: str) -> dict:
    """Extract entities using the Anthropic Python SDK."""
    client = anthropic.Anthropic()
    prompt = EXTRACTION_PROMPT.format(
        entity_types=", ".join(ENTITY_TYPES),
        relationship_types=", ".join(RELATIONSHIP_TYPES),
        text=text
    )
    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=2048,
        messages=[{"role": "user", "content": prompt}]
    )
    content = response.content[0].text
    # Extract JSON from response (handle markdown code blocks)
    json_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', content, re.DOTALL)
    if json_match:
        return json.loads(json_match.group(1))
    return json.loads(content)


def _extract_with_requests(text: str) -> dict:
    """Extract entities using raw HTTP requests to Anthropic API."""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise ValueError("ANTHROPIC_API_KEY not set in environment")
    
    prompt = EXTRACTION_PROMPT.format(
        entity_types=", ".join(ENTITY_TYPES),
        relationship_types=", ".join(RELATIONSHIP_TYPES),
        text=text
    )
    
    response = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": api_key,
            "content-type": "application/json",
            "anthropic-version": "2023-06-01"
        },
        json={
            "model": "claude-sonnet-4-20250514",
            "max_tokens": 2048,
            "messages": [{"role": "user", "content": prompt}]
        },
        timeout=30
    )
    response.raise_for_status()
    content = response.json()["content"][0]["text"]
    json_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', content, re.DOTALL)
    if json_match:
        return json.loads(json_match.group(1))
    return json.loads(content)


def extract_entities(text: str) -> dict:
    """Extract entities and relationships from text using best available method."""
    if HAS_ANTHROPIC_SDK:
        return _extract_with_anthropic_sdk(text)
    elif HAS_REQUESTS:
        return _extract_with_requests(text)
    else:
        raise RuntimeError("Neither 'anthropic' SDK nor 'requests' library available. Install one: pip install anthropic")


# ─── JarvisMemoryGraph ──────────────────────────────────────────────────────

class JarvisMemoryGraph:
    """
    Graph-based memory system for Jarvis v8.
    
    Stores entities as nodes and relationships as directed edges in a NetworkX
    DiGraph. Supports entity extraction from natural language, semantic querying,
    topic clustering, and JSON persistence.
    """

    def __init__(self, graph_dir: Optional[Path] = None, auto_load: bool = True):
        self.graph_dir = Path(graph_dir) if graph_dir else GRAPH_DIR
        self.graph_file = self.graph_dir / "knowledge_graph.json"
        self.interactions_log = self.graph_dir / "interactions.jsonl"
        self.graph = nx.DiGraph()
        self._interaction_count = 0
        self._ensure_dirs()
        if auto_load:
            self.load_graph()

    def _ensure_dirs(self):
        """Create graph storage directory if needed."""
        self.graph_dir.mkdir(parents=True, exist_ok=True)

    # ─── Core Operations ─────────────────────────────────────────────────

    def add_interaction(self, text: str, source: str = "conversation", 
                        timestamp: Optional[str] = None) -> dict:
        """
        Process text, extract entities/relationships, and add to graph.
        
        Args:
            text: Natural language text to process
            source: Where this interaction came from (conversation, email, etc.)
            timestamp: ISO timestamp; defaults to now
            
        Returns:
            dict with 'entities_added', 'relationships_added', 'extraction' keys
        """
        ts = timestamp or datetime.now(timezone.utc).isoformat()
        interaction_id = hashlib.sha256(f"{ts}:{text}".encode()).hexdigest()[:12]
        
        # Extract entities via LLM
        extraction = extract_entities(text)
        entities = extraction.get("entities", [])
        relationships = extraction.get("relationships", [])
        
        entities_added = 0
        relationships_added = 0
        
        # Add entity nodes
        for entity in entities:
            name = entity["name"].strip()
            etype = entity.get("type", "topic")
            desc = entity.get("description", "")
            aliases = entity.get("aliases", [])
            
            # Resolve to existing node if alias matches
            resolved_name = self._resolve_alias(name) or name
            
            if self.graph.has_node(resolved_name):
                # Update existing node
                node = self.graph.nodes[resolved_name]
                node["mention_count"] = node.get("mention_count", 1) + 1
                node["last_seen"] = ts
                if desc and not node.get("description"):
                    node["description"] = desc
                # Merge aliases
                existing_aliases = set(node.get("aliases", []))
                existing_aliases.update(aliases)
                if name != resolved_name:
                    existing_aliases.add(name)
                node["aliases"] = list(existing_aliases)
            else:
                # Create new node
                self.graph.add_node(
                    resolved_name,
                    type=etype,
                    description=desc,
                    aliases=aliases,
                    first_seen=ts,
                    last_seen=ts,
                    mention_count=1,
                    source=source
                )
                entities_added += 1
        
        # Add relationship edges
        for rel in relationships:
            src = self._resolve_alias(rel["source"].strip()) or rel["source"].strip()
            tgt = self._resolve_alias(rel["target"].strip()) or rel["target"].strip()
            rtype = rel.get("type", "related_to")
            context = rel.get("context", "")
            
            # Auto-create nodes if extraction missed them
            for node_name in [src, tgt]:
                if not self.graph.has_node(node_name):
                    self.graph.add_node(
                        node_name,
                        type="topic",
                        description="",
                        aliases=[],
                        first_seen=ts,
                        last_seen=ts,
                        mention_count=1,
                        source=source
                    )
                    entities_added += 1
            
            # Check for existing edge
            if self.graph.has_edge(src, tgt):
                edge = self.graph.edges[src, tgt]
                existing_types = set(edge.get("types", [edge.get("type", "related_to")]))
                existing_types.add(rtype)
                edge["types"] = list(existing_types)
                edge["last_seen"] = ts
                edge["weight"] = edge.get("weight", 1) + 1
                # Append context
                contexts = edge.get("contexts", [])
                if context and context not in contexts:
                    contexts.append(context)
                    edge["contexts"] = contexts[-10:]  # Keep last 10
            else:
                self.graph.add_edge(
                    src, tgt,
                    type=rtype,
                    types=[rtype],
                    context=context,
                    contexts=[context] if context else [],
                    first_seen=ts,
                    last_seen=ts,
                    weight=1
                )
                relationships_added += 1
        
        # Log interaction
        self._log_interaction(interaction_id, text, source, ts, extraction)
        self._interaction_count += 1
        
        # Auto-save every 5 interactions
        if self._interaction_count % 5 == 0:
            self.save_graph()
        
        return {
            "interaction_id": interaction_id,
            "entities_added": entities_added,
            "relationships_added": relationships_added,
            "total_nodes": self.graph.number_of_nodes(),
            "total_edges": self.graph.number_of_edges(),
            "extraction": extraction
        }

    def add_entity(self, name: str, entity_type: str = "topic", 
                    description: str = "", aliases: Optional[list] = None) -> bool:
        """Manually add an entity node."""
        ts = datetime.now(timezone.utc).isoformat()
        if self.graph.has_node(name):
            return False
        self.graph.add_node(
            name,
            type=entity_type,
            description=description,
            aliases=aliases or [],
            first_seen=ts,
            last_seen=ts,
            mention_count=1,
            source="manual"
        )
        return True

    def add_relationship(self, source: str, target: str, 
                          rel_type: str = "related_to", context: str = "") -> bool:
        """Manually add a relationship edge."""
        ts = datetime.now(timezone.utc).isoformat()
        for node_name in [source, target]:
            if not self.graph.has_node(node_name):
                self.add_entity(node_name)
        
        if not self.graph.has_edge(source, target):
            self.graph.add_edge(
                source, target,
                type=rel_type, types=[rel_type],
                context=context, contexts=[context] if context else [],
                first_seen=ts, last_seen=ts, weight=1
            )
            return True
        return False

    # ─── Query Operations ────────────────────────────────────────────────

    def query_memory(self, topic: str, depth: int = 2, limit: int = 20) -> dict:
        """
        Query the knowledge graph for everything related to a topic.
        
        Args:
            topic: Entity name or search term
            depth: How many hops from the topic to traverse (1-3)
            limit: Maximum number of related nodes to return
            
        Returns:
            dict with 'entity', 'related_nodes', 'relationships', 'clusters'
        """
        depth = max(1, min(3, depth))
        
        # Find the node (try exact match, then case-insensitive, then alias)
        node = self._find_node(topic)
        if not node:
            # Fuzzy search across all nodes
            matches = self._fuzzy_search(topic)
            if not matches:
                return {
                    "entity": None,
                    "related_nodes": [],
                    "relationships": [],
                    "message": f"No entity found matching '{topic}'"
                }
            node = matches[0]["name"]
        
        # BFS to find related nodes within depth
        related = {}
        queue = [(node, 0)]
        visited = {node}
        
        while queue and len(related) < limit:
            current, d = queue.pop(0)
            if d > 0:
                related[current] = {
                    "distance": d,
                    **dict(self.graph.nodes[current])
                }
            if d < depth:
                # Successors (outgoing edges)
                for neighbor in self.graph.successors(current):
                    if neighbor not in visited:
                        visited.add(neighbor)
                        queue.append((neighbor, d + 1))
                # Predecessors (incoming edges)
                for neighbor in self.graph.predecessors(current):
                    if neighbor not in visited:
                        visited.add(neighbor)
                        queue.append((neighbor, d + 1))
        
        # Collect relationships in the subgraph
        subgraph_nodes = {node} | set(related.keys())
        relationships = []
        for src, tgt, data in self.graph.edges(data=True):
            if src in subgraph_nodes and tgt in subgraph_nodes:
                relationships.append({
                    "source": src,
                    "target": tgt,
                    "type": data.get("type", "related_to"),
                    "weight": data.get("weight", 1),
                    "context": data.get("context", "")
                })
        
        # Cluster related nodes by type
        clusters = defaultdict(list)
        for name, data in related.items():
            clusters[data.get("type", "unknown")].append(name)
        
        return {
            "entity": {
                "name": node,
                **dict(self.graph.nodes[node])
            },
            "related_nodes": [
                {"name": name, **data} for name, data in 
                sorted(related.items(), key=lambda x: x[1]["distance"])
            ],
            "relationships": relationships,
            "clusters": dict(clusters)
        }

    def search(self, query: str, entity_type: Optional[str] = None, 
               limit: int = 10) -> list:
        """
        Search nodes by name, description, or alias.
        
        Args:
            query: Search term (case-insensitive substring match)
            entity_type: Filter by type (person, project, etc.)
            limit: Max results
            
        Returns:
            List of matching node dicts
        """
        query_lower = query.lower()
        results = []
        
        for name, data in self.graph.nodes(data=True):
            if entity_type and data.get("type") != entity_type:
                continue
            
            # Check name, description, aliases
            searchable = [
                name.lower(),
                data.get("description", "").lower(),
                *[a.lower() for a in data.get("aliases", [])]
            ]
            
            if any(query_lower in s for s in searchable):
                results.append({
                    "name": name,
                    "type": data.get("type", "unknown"),
                    "description": data.get("description", ""),
                    "mention_count": data.get("mention_count", 1),
                    "last_seen": data.get("last_seen", ""),
                    "connections": self.graph.degree(name)
                })
        
        # Sort by relevance (exact match > mention count > connections)
        def sort_key(r):
            exact = 1000 if r["name"].lower() == query_lower else 0
            return -(exact + r["mention_count"] * 10 + r["connections"])
        
        results.sort(key=sort_key)
        return results[:limit]

    def get_entity(self, name: str) -> Optional[dict]:
        """Get full details for a specific entity."""
        node = self._find_node(name)
        if not node:
            return None
        
        data = dict(self.graph.nodes[node])
        
        # Get all edges
        outgoing = [
            {"target": tgt, **dict(d)} 
            for _, tgt, d in self.graph.out_edges(node, data=True)
        ]
        incoming = [
            {"source": src, **dict(d)} 
            for src, _, d in self.graph.in_edges(node, data=True)
        ]
        
        return {
            "name": node,
            **data,
            "outgoing_relationships": outgoing,
            "incoming_relationships": incoming,
            "total_connections": self.graph.degree(node)
        }

    # ─── Graph Analytics ─────────────────────────────────────────────────

    def get_clusters(self) -> dict:
        """
        Get semantic clusters by finding communities in the graph.
        Uses connected components for the undirected version + type grouping.
        """
        # Type-based clusters
        type_clusters = defaultdict(list)
        for name, data in self.graph.nodes(data=True):
            type_clusters[data.get("type", "unknown")].append(name)
        
        # Community-based clusters (connected components)
        undirected = self.graph.to_undirected()
        communities = []
        for component in nx.connected_components(undirected):
            if len(component) > 1:
                # Find the "hub" (most connected node)
                subgraph = undirected.subgraph(component)
                hub = max(component, key=lambda n: subgraph.degree(n))
                communities.append({
                    "hub": hub,
                    "members": sorted(component),
                    "size": len(component),
                    "density": nx.density(subgraph)
                })
        
        communities.sort(key=lambda c: c["size"], reverse=True)
        
        return {
            "by_type": dict(type_clusters),
            "by_community": communities,
            "total_communities": len(communities)
        }

    def get_important_nodes(self, top_n: int = 10) -> list:
        """Get the most important nodes by PageRank + degree centrality."""
        if self.graph.number_of_nodes() == 0:
            return []
        
        try:
            pagerank = nx.pagerank(self.graph, max_iter=100)
        except (nx.PowerIterationFailedConvergence, ZeroDivisionError):
            pagerank = {n: 1.0 / self.graph.number_of_nodes() for n in self.graph.nodes()}
        
        degree_centrality = nx.degree_centrality(self.graph)
        
        scores = []
        for name in self.graph.nodes():
            data = self.graph.nodes[name]
            combined = (
                pagerank.get(name, 0) * 0.4 + 
                degree_centrality.get(name, 0) * 0.3 + 
                (data.get("mention_count", 1) / max(1, max(
                    d.get("mention_count", 1) for _, d in self.graph.nodes(data=True)
                ))) * 0.3
            )
            scores.append({
                "name": name,
                "type": data.get("type", "unknown"),
                "score": round(combined, 4),
                "pagerank": round(pagerank.get(name, 0), 4),
                "degree_centrality": round(degree_centrality.get(name, 0), 4),
                "mention_count": data.get("mention_count", 1),
                "connections": self.graph.degree(name)
            })
        
        scores.sort(key=lambda x: x["score"], reverse=True)
        return scores[:top_n]

    def get_stats(self) -> dict:
        """Get graph statistics."""
        type_counts = defaultdict(int)
        for _, data in self.graph.nodes(data=True):
            type_counts[data.get("type", "unknown")] += 1
        
        rel_type_counts = defaultdict(int)
        for _, _, data in self.graph.edges(data=True):
            rel_type_counts[data.get("type", "unknown")] += 1
        
        return {
            "total_nodes": self.graph.number_of_nodes(),
            "total_edges": self.graph.number_of_edges(),
            "node_types": dict(type_counts),
            "relationship_types": dict(rel_type_counts),
            "density": round(nx.density(self.graph), 6) if self.graph.number_of_nodes() > 0 else 0,
            "connected_components": nx.number_weakly_connected_components(self.graph),
            "interactions_processed": self._interaction_count
        }

    # ─── Visualization Data ──────────────────────────────────────────────

    def get_graph(self) -> dict:
        """
        Return full graph data suitable for visualization (D3.js, vis.js, etc).
        
        Returns:
            dict with 'nodes' and 'edges' arrays
        """
        nodes = []
        for name, data in self.graph.nodes(data=True):
            nodes.append({
                "id": name,
                "label": name,
                "type": data.get("type", "unknown"),
                "description": data.get("description", ""),
                "mention_count": data.get("mention_count", 1),
                "first_seen": data.get("first_seen", ""),
                "last_seen": data.get("last_seen", ""),
                "connections": self.graph.degree(name)
            })
        
        edges = []
        for src, tgt, data in self.graph.edges(data=True):
            edges.append({
                "source": src,
                "target": tgt,
                "type": data.get("type", "related_to"),
                "types": data.get("types", []),
                "weight": data.get("weight", 1),
                "context": data.get("context", ""),
                "first_seen": data.get("first_seen", ""),
                "last_seen": data.get("last_seen", "")
            })
        
        return {
            "nodes": nodes,
            "edges": edges,
            "stats": self.get_stats(),
            "exported_at": datetime.now(timezone.utc).isoformat()
        }

    # ─── Persistence ─────────────────────────────────────────────────────

    def save_graph(self, path: Optional[str] = None) -> str:
        """Save graph to JSON file."""
        filepath = Path(path) if path else self.graph_file
        filepath.parent.mkdir(parents=True, exist_ok=True)
        
        data = {
            "metadata": {
                "version": "1.0.0",
                "saved_at": datetime.now(timezone.utc).isoformat(),
                "total_nodes": self.graph.number_of_nodes(),
                "total_edges": self.graph.number_of_edges(),
                "interactions_processed": self._interaction_count
            },
            "nodes": [],
            "edges": []
        }
        
        for name, attrs in self.graph.nodes(data=True):
            # Serialize datetime objects
            serialized = {}
            for k, v in attrs.items():
                if isinstance(v, datetime):
                    serialized[k] = v.isoformat()
                else:
                    serialized[k] = v
            data["nodes"].append({"name": name, **serialized})
        
        for src, tgt, attrs in self.graph.edges(data=True):
            serialized = {}
            for k, v in attrs.items():
                if isinstance(v, datetime):
                    serialized[k] = v.isoformat()
                else:
                    serialized[k] = v
            data["edges"].append({"source": src, "target": tgt, **serialized})
        
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        
        return str(filepath)

    def load_graph(self, path: Optional[str] = None) -> bool:
        """Load graph from JSON file."""
        filepath = Path(path) if path else self.graph_file
        
        if not filepath.exists():
            return False
        
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
            
            self.graph.clear()
            
            for node in data.get("nodes", []):
                name = node.pop("name")
                self.graph.add_node(name, **node)
            
            for edge in data.get("edges", []):
                src = edge.pop("source")
                tgt = edge.pop("target")
                self.graph.add_edge(src, tgt, **edge)
            
            metadata = data.get("metadata", {})
            self._interaction_count = metadata.get("interactions_processed", 0)
            
            return True
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            print(f"[MemoryGraph] Failed to load graph: {e}", file=sys.stderr)
            return False

    def export_graphml(self, path: Optional[str] = None) -> str:
        """Export to GraphML format for tools like Gephi."""
        filepath = Path(path) if path else (self.graph_dir / "knowledge_graph.graphml")
        
        # GraphML doesn't support list attributes, so flatten
        export_graph = self.graph.copy()
        for _, data in export_graph.nodes(data=True):
            for key in list(data.keys()):
                if isinstance(data[key], list):
                    data[key] = ", ".join(str(x) for x in data[key])
        for _, _, data in export_graph.edges(data=True):
            for key in list(data.keys()):
                if isinstance(data[key], list):
                    data[key] = ", ".join(str(x) for x in data[key])
        
        nx.write_graphml(export_graph, str(filepath))
        return str(filepath)

    # ─── Maintenance ─────────────────────────────────────────────────────

    def merge_nodes(self, keep: str, remove: str):
        """Merge two nodes, keeping one and transferring all edges from the other."""
        if not self.graph.has_node(keep) or not self.graph.has_node(remove):
            return False
        
        # Transfer edges
        for _, tgt, data in list(self.graph.out_edges(remove, data=True)):
            if tgt != keep:
                if not self.graph.has_edge(keep, tgt):
                    self.graph.add_edge(keep, tgt, **data)
        
        for src, _, data in list(self.graph.in_edges(remove, data=True)):
            if src != keep:
                if not self.graph.has_edge(src, keep):
                    self.graph.add_edge(src, keep, **data)
        
        # Merge aliases
        keep_aliases = set(self.graph.nodes[keep].get("aliases", []))
        keep_aliases.add(remove)
        keep_aliases.update(self.graph.nodes[remove].get("aliases", []))
        self.graph.nodes[keep]["aliases"] = list(keep_aliases)
        
        # Sum mention counts
        self.graph.nodes[keep]["mention_count"] = (
            self.graph.nodes[keep].get("mention_count", 1) + 
            self.graph.nodes[remove].get("mention_count", 1)
        )
        
        self.graph.remove_node(remove)
        return True

    def prune(self, min_mentions: int = 1, older_than_days: Optional[int] = None):
        """Remove low-value nodes that are rarely mentioned or very old."""
        to_remove = []
        now = datetime.now(timezone.utc)
        
        for name, data in self.graph.nodes(data=True):
            if data.get("mention_count", 1) < min_mentions:
                to_remove.append(name)
            elif older_than_days:
                last_seen = data.get("last_seen", "")
                if last_seen:
                    try:
                        last_dt = datetime.fromisoformat(last_seen.replace("Z", "+00:00"))
                        if (now - last_dt).days > older_than_days:
                            to_remove.append(name)
                    except ValueError:
                        pass
        
        for name in to_remove:
            self.graph.remove_node(name)
        
        return len(to_remove)

    # ─── Internal Helpers ────────────────────────────────────────────────

    def _find_node(self, name: str) -> Optional[str]:
        """Find a node by exact name, case-insensitive match, or alias."""
        # Exact match
        if self.graph.has_node(name):
            return name
        
        # Case-insensitive
        name_lower = name.lower()
        for n in self.graph.nodes():
            if n.lower() == name_lower:
                return n
        
        # Alias match
        for n, data in self.graph.nodes(data=True):
            aliases = [a.lower() for a in data.get("aliases", [])]
            if name_lower in aliases:
                return n
        
        return None

    def _resolve_alias(self, name: str) -> Optional[str]:
        """Resolve a name to an existing node via alias lookup."""
        return self._find_node(name)

    def _fuzzy_search(self, query: str, limit: int = 5) -> list:
        """Simple fuzzy search across node names."""
        query_lower = query.lower()
        scored = []
        for n, data in self.graph.nodes(data=True):
            n_lower = n.lower()
            # Exact substring match
            if query_lower in n_lower:
                scored.append((n, 100 - len(n_lower), data))
            # Partial word match
            elif any(query_lower in word for word in n_lower.split()):
                scored.append((n, 50 - len(n_lower), data))
            # Check aliases
            elif any(query_lower in a.lower() for a in data.get("aliases", [])):
                scored.append((n, 30, data))
        
        scored.sort(key=lambda x: x[1], reverse=True)
        return [{"name": n, "score": s, **dict(d)} for n, s, d in scored[:limit]]

    def _log_interaction(self, interaction_id: str, text: str, 
                          source: str, timestamp: str, extraction: dict):
        """Append interaction to JSONL log."""
        entry = {
            "id": interaction_id,
            "text": text,
            "source": source,
            "timestamp": timestamp,
            "entities_count": len(extraction.get("entities", [])),
            "relationships_count": len(extraction.get("relationships", []))
        }
        with open(self.interactions_log, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


# ─── CLI Interface ───────────────────────────────────────────────────────────

def main():
    """CLI for testing the knowledge graph."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Jarvis v8 Knowledge Graph")
    sub = parser.add_subparsers(dest="command")
    
    # add
    add_parser = sub.add_parser("add", help="Add interaction text")
    add_parser.add_argument("text", help="Text to process")
    
    # query
    query_parser = sub.add_parser("query", help="Query memory")
    query_parser.add_argument("topic", help="Topic to query")
    query_parser.add_argument("--depth", type=int, default=2)
    
    # search
    search_parser = sub.add_parser("search", help="Search entities")
    search_parser.add_argument("query", help="Search term")
    search_parser.add_argument("--type", dest="entity_type", default=None)
    
    # stats
    sub.add_parser("stats", help="Show graph statistics")
    
    # important
    sub.add_parser("important", help="Show most important nodes")
    
    # export
    export_parser = sub.add_parser("export", help="Export graph")
    export_parser.add_argument("--format", choices=["json", "graphml"], default="json")
    export_parser.add_argument("--output", default=None)
    
    args = parser.parse_args()
    graph = JarvisMemoryGraph()
    
    if args.command == "add":
        result = graph.add_interaction(args.text)
        graph.save_graph()
        print(json.dumps(result, indent=2, default=str))
    
    elif args.command == "query":
        result = graph.query_memory(args.topic, depth=args.depth)
        print(json.dumps(result, indent=2, default=str))
    
    elif args.command == "search":
        results = graph.search(args.query, entity_type=args.entity_type)
        print(json.dumps(results, indent=2, default=str))
    
    elif args.command == "stats":
        print(json.dumps(graph.get_stats(), indent=2))
    
    elif args.command == "important":
        results = graph.get_important_nodes()
        print(json.dumps(results, indent=2))
    
    elif args.command == "export":
        if args.format == "graphml":
            path = graph.export_graphml(args.output)
        else:
            path = graph.save_graph(args.output)
        print(f"Exported to: {path}")
    
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
