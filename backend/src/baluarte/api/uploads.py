"""Reading a file sent as the raw request body."""

from fastapi import HTTPException, Request, status


async def read_upload(request: Request, limit: int, too_large: str) -> bytes:
    """The body, refused with 413 and ``too_large`` once it is over ``limit`` bytes."""
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > limit:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, too_large)
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, too_large)
        chunks.append(chunk)
    return b"".join(chunks)
