from fastapi import APIRouter, HTTPException

from ..dependencies import db
from ..schemas import CreateMemoryReq, MemoryItem, UpdateMemoryReq


router = APIRouter()


@router.get("/api/memories", response_model=list[MemoryItem])
def list_memories(user_id: str = "default"):
    return db.list_memories(user_id)


@router.post("/api/memories", response_model=MemoryItem)
def create_memory(req: CreateMemoryReq):
    db.create_memory(req.user_id, req.key, req.value, req.kind, req.confidence)
    items = db.list_memories(req.user_id)
    for item in items:
        if item["key"] == req.key:
            return item
    raise HTTPException(status_code=500, detail="Failed to create memory")


@router.patch("/api/memories/{memory_id}", response_model=MemoryItem)
def update_memory(memory_id: str, req: UpdateMemoryReq):
    if not db.update_memory(memory_id, req.key, req.value, req.kind, req.confidence):
        raise HTTPException(status_code=404, detail="Memory not found")
    for item in db.list_memories("default"):
        if item["id"] == memory_id:
            return item
    raise HTTPException(status_code=404, detail="Memory not found")


@router.delete("/api/memories/{memory_id}")
def delete_memory(memory_id: str):
    if not db.delete_memory(memory_id):
        raise HTTPException(status_code=404, detail="Memory not found")
    return {"ok": True}
