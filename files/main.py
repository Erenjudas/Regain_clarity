"""
main.py — Clarity API entry point
Run: uvicorn main:app --reload --host 0.0.0.0 --port 8000
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes import router
from app.rag.knowledge_base import initialize_knowledge_bases
from config import API_HOST, API_PORT

app = FastAPI(
    title       = "Clarity API",
    description = "Real-time mental health + content intelligence for Gen Z",
    version     = "1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins  = ["*"],   # tighten in production
    allow_methods  = ["*"],
    allow_headers  = ["*"],
)

@app.on_event("startup")
async def startup():
    print("🧠 Clarity starting up...")
    initialize_knowledge_bases()
    print("✅ All systems ready")

app.include_router(router, prefix="/api")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=API_HOST, port=API_PORT, reload=True)
