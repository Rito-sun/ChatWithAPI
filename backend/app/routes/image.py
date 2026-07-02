from fastapi import APIRouter

from ..schemas import GenerateImageReq
from ..services.image_service import generate_conversation_image


router = APIRouter()


@router.post("/api/conversations/{conversation_id}/image")
def generate_conversation_image_route(conversation_id: str, req: GenerateImageReq):
    return generate_conversation_image(conversation_id, req)
