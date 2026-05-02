from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, HttpUrl
from typing import Optional, Dict, List
import secrets
import qrcode
from io import BytesIO
from fastapi.responses import RedirectResponse, Response
from datetime import datetime, timezone
import urllib.parse

app = FastAPI(title="QR Code Generator")

# In-memory database
# Schema for qr_db:
# {
#    token: {
#        "token": str,
#        "original_url": str,
#        "short_url": str,
#        "qr_code_url": str,
#        "created_at": datetime,
#        "expires_at": Optional[datetime],
#        "is_deleted": bool
#    }
# }
qr_db: Dict[str, dict] = {}

# Schema for analytics_db:
# {
#    token: {
#        "total_scans": int,
#        "scans_by_day": Dict[str, int] # e.g. "2023-10-27": 5
#    }
# }
analytics_db: Dict[str, dict] = {}

class QRCodeCreate(BaseModel):
    url: str
    expires_at: Optional[datetime] = None

class QRCodeUpdate(BaseModel):
    url: Optional[str] = None
    expires_at: Optional[datetime] = None

def generate_token(length: int = 8) -> str:
    while True:
        token = secrets.token_urlsafe(length)[:length]
        if token not in qr_db:
            return token

def normalize_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if not parsed.scheme:
        parsed = urllib.parse.urlparse(f"https://{url}")

    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()

    # Remove default ports
    if scheme == 'http' and netloc.endswith(':80'):
        netloc = netloc[:-3]
    elif scheme == 'https' and netloc.endswith(':443'):
        netloc = netloc[:-4]

    path = parsed.path
    if path == '':
        path = '/'

    return urllib.parse.urlunparse((scheme, netloc, path, parsed.params, parsed.query, parsed.fragment))

@app.get("/")
def read_root():
    return {"message": "Welcome to the QR Code Generator API"}

@app.post("/api/qr/create")
def create_qr(data: QRCodeCreate, request: Request):
    try:
        normalized_url = normalize_url(data.url)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid URL")

    token = generate_token()
    base_url = str(request.base_url).rstrip('/')
    short_url = f"{base_url}/r/{token}"
    qr_code_url = f"{base_url}/api/qr/{token}/image"

    qr_db[token] = {
        "token": token,
        "original_url": normalized_url,
        "short_url": short_url,
        "qr_code_url": qr_code_url,
        "created_at": datetime.now(timezone.utc),
        "expires_at": data.expires_at,
        "is_deleted": False
    }

    analytics_db[token] = {
        "total_scans": 0,
        "scans_by_day": {}
    }

    return qr_db[token]

@app.get("/api/qr/{token}")
def get_qr_info(token: str):
    if token not in qr_db:
        raise HTTPException(status_code=404, detail="Token not found")

    record = qr_db[token]

    if record["is_deleted"]:
        raise HTTPException(status_code=410, detail="QR code has been deleted")

    if record["expires_at"] and record["expires_at"].tzinfo is None:
        record["expires_at"] = record["expires_at"].replace(tzinfo=timezone.utc)

    if record["expires_at"] and datetime.now(timezone.utc) > record["expires_at"]:
        raise HTTPException(status_code=410, detail="QR code has expired")

    return record

@app.get("/r/{token}")
def redirect_to_url(token: str):
    if token not in qr_db:
        raise HTTPException(status_code=404, detail="Token not found")

    record = qr_db[token]

    if record["is_deleted"]:
        raise HTTPException(status_code=410, detail="QR code has been deleted")

    if record["expires_at"] and record["expires_at"].tzinfo is None:
        # Convert naive datetime to aware if necessary
        record["expires_at"] = record["expires_at"].replace(tzinfo=timezone.utc)

    if record["expires_at"] and datetime.now(timezone.utc) > record["expires_at"]:
        raise HTTPException(status_code=410, detail="QR code has expired")

    # Update analytics
    analytics_db[token]["total_scans"] += 1
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    analytics_db[token]["scans_by_day"][today] = analytics_db[token]["scans_by_day"].get(today, 0) + 1

    return RedirectResponse(url=record["original_url"], status_code=302)

@app.patch("/api/qr/{token}")
def update_qr(token: str, data: QRCodeUpdate):
    if token not in qr_db:
        raise HTTPException(status_code=404, detail="Token not found")

    record = qr_db[token]
    if record["is_deleted"]:
        raise HTTPException(status_code=410, detail="QR code has been deleted")

    if data.url is not None:
        record["original_url"] = normalize_url(data.url)

    if data.expires_at is not None:
        record["expires_at"] = data.expires_at

    return record

@app.delete("/api/qr/{token}")
def delete_qr(token: str):
    if token not in qr_db:
        raise HTTPException(status_code=404, detail="Token not found")

    qr_db[token]["is_deleted"] = True
    return {"message": "QR code successfully deleted"}

@app.get("/api/qr/{token}/image")
def get_qr_image(token: str):
    if token not in qr_db:
        raise HTTPException(status_code=404, detail="Token not found")

    record = qr_db[token]
    if record["is_deleted"]:
        raise HTTPException(status_code=410, detail="QR code has been deleted")

    # Check expiration
    if record["expires_at"] and record["expires_at"].tzinfo is None:
        record["expires_at"] = record["expires_at"].replace(tzinfo=timezone.utc)
    if record["expires_at"] and datetime.now(timezone.utc) > record["expires_at"]:
        raise HTTPException(status_code=410, detail="QR code has expired")

    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=10,
        border=4,
    )
    qr.add_data(record["short_url"])
    qr.make(fit=True)

    img = qr.make_image(fill_color="black", back_color="white")

    # Save image to bytes buffer
    buffer = BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)

    return Response(content=buffer.getvalue(), media_type="image/png")

@app.get("/api/qr/{token}/analytics")
def get_qr_analytics(token: str):
    if token not in qr_db:
        raise HTTPException(status_code=404, detail="Token not found")

    # We return analytics even if deleted/expired, since owner might want history
    return {
        "token": token,
        "total_scans": analytics_db[token]["total_scans"],
        "scans_by_day": [{"date": k, "scans": v} for k, v in analytics_db[token]["scans_by_day"].items()]
    }
