from pathlib import Path
import sys

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .routes.chat import router as chat_router
from .routes.conversation import router as conversation_router
from .routes.image import router as image_router
from .routes.memory import router as memory_router


app = FastAPI(title="ChatGPT-like App")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat_router)
app.include_router(conversation_router)
app.include_router(memory_router)
app.include_router(image_router)


@app.get("/api/health")
def health():
    return {"ok": True}


def _frontend_dir() -> Path:
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        meipass_dir = Path(getattr(sys, "_MEIPASS", exe_dir))
        for candidate in (exe_dir / "frontend", meipass_dir / "frontend"):
            if candidate.exists():
                return candidate
        return exe_dir / "frontend"
    return Path(__file__).resolve().parents[2] / "frontend"


frontend_dir = _frontend_dir()
app.mount("/assets", StaticFiles(directory=frontend_dir), name="assets")


@app.get("/")
def index():
    return FileResponse(frontend_dir / "index.html", headers={"Cache-Control": "no-store"})
