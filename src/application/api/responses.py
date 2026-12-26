"""Response helpers shared by the routers."""
from fastapi import Response


def excel_response(content: bytes, filename: str) -> Response:
    """An .xlsx file the browser downloads."""
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )
