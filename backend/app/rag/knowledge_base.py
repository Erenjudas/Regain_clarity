"""
app/rag/knowledge_base.py
Builds and queries the ChromaDB vector store.
Uses sentence-transformers/all-MiniLM-L6-v2 — tiny (80 MB), runs fine on GPU.
"""

import hashlib
from pathlib import Path
from config import DB_DIR, DATA_DIR, EMBEDDING_MODEL, CHROMA_COLLECTION_CBT, RAG_TOP_K, DEVICE

try:
    import chromadb
    from chromadb.utils import embedding_functions

    # ── Embedding function (auto-selects CUDA or CPU via config.DEVICE) ──────────
    _ef = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name=EMBEDDING_MODEL,
        device=DEVICE,
    )

    # ── ChromaDB client (persistent — survives restarts) ──────────────────────────
    _client = chromadb.PersistentClient(path=str(DB_DIR))
    _CHROMA_AVAILABLE = True
except ImportError:
    chromadb = None
    embedding_functions = None
    _ef = None
    _client = None
    _CHROMA_AVAILABLE = False


class _InMemoryCollection:
    """Lightweight in-memory fallback when ChromaDB is not installed (e.g. Vercel)."""

    def __init__(self, name: str):
        self.name = name
        self._docs: dict[str, str] = {}

    def count(self) -> int:
        return len(self._docs)

    def upsert(self, documents: list[str], ids: list[str]):
        for doc_id, doc in zip(ids, documents):
            self._docs[doc_id] = doc

    def query(self, query_texts: list[str], n_results: int = 3):
        if not self._docs or not query_texts:
            return {"documents": [[]]}
        q_words = set(query_texts[0].lower().split())
        scored = []
        for doc in self._docs.values():
            d_words = set(doc.lower().split())
            overlap = len(q_words & d_words)
            scored.append((overlap, doc))
        scored.sort(key=lambda x: x[0], reverse=True)
        return {"documents": [[doc for _, doc in scored[:n_results]]]}


class KnowledgeBase:
    """
    Generic RAG wrapper around a ChromaDB collection (with in-memory fallback).
    """

    def __init__(self, collection_name: str):
        self.collection_name = collection_name
        if _CHROMA_AVAILABLE and _client is not None:
            self.collection = _client.get_or_create_collection(
                name=collection_name,
                embedding_function=_ef,
                metadata={"hnsw:space": "cosine"},
            )
        else:
            self.collection = _InMemoryCollection(collection_name)

    def load_text_file(self, filepath: Path, chunk_size: int = 1500):
        """
        Parses a structured text file into technique blocks and upserts into ChromaDB.
        Automatically re-indexes whenever the source file's SHA-256 hash changes.
        """
        if not filepath.exists():
            print(f"[KB:{self.collection.name}] File not found: {filepath}")
            return

        text = filepath.read_text(encoding="utf-8")
        file_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
        hash_marker = DB_DIR / f"{self.collection_name}.sha256"

        if self.collection.count() > 0 and hash_marker.exists():
            if hash_marker.read_text(encoding="utf-8").strip() == file_hash:
                print(f"[KB:{self.collection.name}] Already up-to-date — skipping.")
                return

        # Clear stale or broken chunks before re-indexing updated knowledge base
        existing = self.collection.get()
        if existing and existing.get("ids"):
            self.collection.delete(ids=existing["ids"])

        chunks = self._chunk(text, chunk_size)

        if not chunks:
            print(f"[KB:{self.collection.name}] No valid chunks found in {filepath.name}")
            return

        self.collection.upsert(
            documents=chunks,
            ids=[f"chunk_{i}" for i in range(len(chunks))],
        )
        hash_marker.write_text(file_hash, encoding="utf-8")

        print(f"[KB:{self.collection.name}] Indexed {len(chunks)} chunks from {filepath.name}")

    def query(self, query_text: str, n_results: int = RAG_TOP_K) -> list[str]:
        """
        Returns top-k most relevant text chunks.

        Important fix:
        If the collection is empty, return [] instead of asking ChromaDB for
        zero results. ChromaDB raises:
        TypeError: Number of requested results 0, cannot be negative, or zero.
        """
        count = self.collection.count()

        if count <= 0:
            print(f"[KB:{self.collection.name}] Empty collection — using fallback intervention.")
            return []

        safe_n = max(1, min(n_results, count))

        results = self.collection.query(
            query_texts=[query_text],
            n_results=safe_n,
        )

        return results["documents"][0] if results.get("documents") else []

    def add_documents(self, docs: list[str], ids: list[str] = None):
        if not docs:
            return

        if ids is None:
            start = self.collection.count()
            ids = [f"doc_{start + i}" for i in range(len(docs))]

        self.collection.upsert(documents=docs, ids=ids)

    # ── Internal ──────────────────────────────────────────────────────────────

    def _chunk(self, text: str, chunk_size: int) -> list[str]:
        """Split by TECHNIQUE blocks while preserving line structure for _parse_technique()."""
        normalized = text.replace("\r\n", "\n").strip()
        blocks = normalized.split("\n\nTECHNIQUE:")
        chunks = []

        for i, block in enumerate(blocks):
            block = block.strip()
            if not block:
                continue

            if i > 0 or not block.startswith("TECHNIQUE:"):
                if not block.startswith("TECHNIQUE:"):
                    block = "TECHNIQUE: " + block

            if len(block) <= chunk_size:
                chunks.append(block)
            else:
                # Split by lines rather than words so TECHNIQUE/DURATION/WHY/steps stay intact
                lines = block.splitlines()
                current = []
                for line in lines:
                    candidate = "\n".join(current + [line])
                    if current and len(candidate) > chunk_size:
                        chunks.append("\n".join(current))
                        current = [line]
                    else:
                        current.append(line)
                if current:
                    chunks.append("\n".join(current))

        return [c for c in chunks if len(c.strip()) > 20]


# ── Pre-built instances ───────────────────────────────────────────────────────
cbt_kb = KnowledgeBase(CHROMA_COLLECTION_CBT)


def initialize_knowledge_bases():
    """Call once at app startup."""
    cbt_path = DATA_DIR / "cbt_techniques.txt"

    if cbt_path.exists():
        cbt_kb.load_text_file(cbt_path)
    else:
        print(f"[KB] Warning: {cbt_path} not found")

    print("[KB] Knowledge bases ready ✓")


# ── Standalone test ───────────────────────────────────────────────────────────
if __name__ == "__main__":
    initialize_knowledge_bases()
    results = cbt_kb.query("I feel anxious and can't stop scrolling bad news")

    for i, r in enumerate(results):
        print(f"\n── Result {i + 1} ──\n{r[:200]}")
