"""景点图片回退接口。"""

from fastapi import APIRouter, HTTPException

from ...services.unsplash_service import get_unsplash_service

router = APIRouter(prefix="/poi", tags=["景点"])

@router.get(
    "/photo",
    summary="获取景点图片",
    description="根据景点名称从Unsplash获取图片"
)
def get_attraction_photo(name: str, city: str = ""):
    """
    获取景点图片

    Args:
        name: 景点名称

    Returns:
        图片URL
    """
    try:
        unsplash_service = get_unsplash_service()

        photo_url = None
        if unsplash_service.access_key:
            photo_url = unsplash_service.get_photo_url(f"{city} {name}".strip())

        return {
            "success": True,
            "message": "获取图片成功",
            "data": {
                "name": name,
                "photo_url": photo_url
            }
        }

    except Exception as e:
        print(f"❌ 获取景点图片失败: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail=f"获取景点图片失败: {str(e)}"
        )

