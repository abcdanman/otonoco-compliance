import os
import json
import asyncio
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, UploadFile, File, Depends, HTTPException, BackgroundTasks
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse
from sqlalchemy.orm import Session
from sqlalchemy import or_, func
from dotenv import load_dotenv

load_dotenv()

from database import Document, SessionLocal, init_db, get_db
from ingester import extract_text
from extractor import extract_compliance_data

UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

app = FastAPI(title="Compliance Agent", version="1.0.0")
init_db()

# ── Background processing ────────────────────────────────────────────────────

async def process_document(doc_id: int, file_path: str):
    db = SessionLocal()
    try:
        doc = db.query(Document).filter(Document.id == doc_id).first()
        if not doc:
            return

        doc.status = "processing"
        db.commit()

        # 1. Extract raw text
        raw_text = extract_text(file_path)
        doc.raw_content = raw_text[:500_000]  # cap storage

        # 2. Extract structured fields with Claude
        data = await extract_compliance_data(raw_text, doc.filename)

        doc.title = data.get("title")
        doc.country = data.get("country")
        doc.issuing_body = data.get("issuing_body")
        doc.document_type = data.get("document_type")
        doc.issue_date = data.get("issue_date")
        doc.effective_date = data.get("effective_date")
        doc.expiry_date = data.get("expiry_date")
        doc.review_date = data.get("review_date")
        doc.industries = data.get("industries", [])
        doc.topics = data.get("topics", [])
        doc.references = data.get("references", [])
        doc.summary = data.get("summary")
        doc.key_requirements = data.get("key_requirements", [])
        doc.status = "processed"
        doc.updated_at = datetime.utcnow()
        db.commit()

    except Exception as e:
        doc = db.query(Document).filter(Document.id == doc_id).first()
        if doc:
            doc.status = "failed"
            doc.error_message = str(e)
            db.commit()
    finally:
        db.close()


# ── Upload endpoint ──────────────────────────────────────────────────────────

@app.post("/api/upload")
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    content = await file.read()
    save_path = UPLOAD_DIR / file.filename
    save_path.write_bytes(content)

    doc = Document(filename=file.filename, file_type=Path(file.filename).suffix.lower(), status="pending")
    db.add(doc)
    db.commit()
    db.refresh(doc)

    background_tasks.add_task(process_document, doc.id, str(save_path))
    return {"id": doc.id, "filename": file.filename, "status": "processing"}


@app.post("/api/upload-batch")
async def upload_batch(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
):
    results = []
    for file in files:
        content = await file.read()
        save_path = UPLOAD_DIR / file.filename
        save_path.write_bytes(content)

        doc = Document(filename=file.filename, file_type=Path(file.filename).suffix.lower(), status="pending")
        db.add(doc)
        db.commit()
        db.refresh(doc)

        background_tasks.add_task(process_document, doc.id, str(save_path))
        results.append({"id": doc.id, "filename": file.filename})

    return {"uploaded": len(results), "documents": results}


# ── Query endpoints ──────────────────────────────────────────────────────────

@app.get("/api/documents")
def list_documents(
    search: Optional[str] = None,
    country: Optional[str] = None,
    document_type: Optional[str] = None,
    issuing_body: Optional[str] = None,
    industry: Optional[str] = None,
    topic: Optional[str] = None,
    status: Optional[str] = None,
    issue_year: Optional[int] = None,
    sort_by: Optional[str] = "created_at",
    sort_dir: Optional[str] = "desc",
    page: int = 1,
    page_size: int = 50,
    db: Session = Depends(get_db),
):
    q = db.query(Document)

    if search:
        term = f"%{search}%"
        q = q.filter(or_(
            Document.title.ilike(term),
            Document.summary.ilike(term),
            Document.filename.ilike(term),
            Document.issuing_body.ilike(term),
        ))
    if country:
        q = q.filter(Document.country.ilike(f"%{country}%"))
    if document_type:
        q = q.filter(Document.document_type.ilike(f"%{document_type}%"))
    if issuing_body:
        q = q.filter(Document.issuing_body.ilike(f"%{issuing_body}%"))
    if status:
        q = q.filter(Document.status == status)
    if issue_year:
        q = q.filter(Document.issue_date.like(f"{issue_year}%"))
    # JSON array filters (SQLite-compatible)
    if industry:
        q = q.filter(Document.industries.contains(industry))
    if topic:
        q = q.filter(Document.topics.contains(topic))

    total = q.count()

    sort_col = getattr(Document, sort_by, Document.created_at)
    if sort_dir == "desc":
        q = q.order_by(sort_col.desc())
    else:
        q = q.order_by(sort_col.asc())

    docs = q.offset((page - 1) * page_size).limit(page_size).all()

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "documents": [_doc_to_dict(d) for d in docs],
    }


@app.get("/api/documents/{doc_id}")
def get_document(doc_id: int, db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    return _doc_to_dict(doc, include_raw=True)


@app.get("/api/analytics")
def analytics(db: Session = Depends(get_db)):
    total = db.query(Document).count()
    processed = db.query(Document).filter(Document.status == "processed").count()
    failed = db.query(Document).filter(Document.status == "failed").count()
    pending = db.query(Document).filter(Document.status.in_(["pending", "processing"])).count()

    # Country distribution
    countries = (
        db.query(Document.country, func.count(Document.id))
        .filter(Document.status == "processed", Document.country.isnot(None))
        .group_by(Document.country)
        .order_by(func.count(Document.id).desc())
        .all()
    )

    # Document type distribution
    doc_types = (
        db.query(Document.document_type, func.count(Document.id))
        .filter(Document.status == "processed", Document.document_type.isnot(None))
        .group_by(Document.document_type)
        .order_by(func.count(Document.id).desc())
        .all()
    )

    # Issuing body distribution (top 10)
    issuers = (
        db.query(Document.issuing_body, func.count(Document.id))
        .filter(Document.status == "processed", Document.issuing_body.isnot(None))
        .group_by(Document.issuing_body)
        .order_by(func.count(Document.id).desc())
        .limit(10)
        .all()
    )

    # Timeline: documents by issue year
    timeline = (
        db.query(
            func.substr(Document.issue_date, 1, 4).label("year"),
            func.count(Document.id)
        )
        .filter(Document.status == "processed", Document.issue_date.isnot(None))
        .group_by("year")
        .order_by("year")
        .all()
    )

    # Upcoming effective dates (next 90 days)
    today = datetime.utcnow().strftime("%Y-%m-%d")
    future = datetime.utcnow().replace(year=datetime.utcnow().year + 1).strftime("%Y-%m-%d")
    upcoming = (
        db.query(Document)
        .filter(
            Document.status == "processed",
            Document.effective_date >= today,
            Document.effective_date <= future,
        )
        .order_by(Document.effective_date)
        .limit(20)
        .all()
    )

    return {
        "totals": {"total": total, "processed": processed, "failed": failed, "pending": pending},
        "by_country": [{"country": c, "count": n} for c, n in countries],
        "by_type": [{"type": t, "count": n} for t, n in doc_types],
        "by_issuer": [{"issuer": i, "count": n} for i, n in issuers],
        "timeline": [{"year": y, "count": n} for y, n in timeline if y],
        "upcoming_effective": [_doc_to_dict(d) for d in upcoming],
    }


@app.get("/api/filters")
def get_filter_options(db: Session = Depends(get_db)):
    """Return distinct values for filter dropdowns."""
    countries = [r[0] for r in db.query(Document.country).filter(Document.country.isnot(None)).distinct().all()]
    doc_types = [r[0] for r in db.query(Document.document_type).filter(Document.document_type.isnot(None)).distinct().all()]
    issuers = [r[0] for r in db.query(Document.issuing_body).filter(Document.issuing_body.isnot(None)).distinct().all()]
    return {"countries": sorted(countries), "document_types": sorted(doc_types), "issuers": sorted(issuers)}


# ── Serve frontend ───────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
def serve_ui():
    html_path = Path("static/index.html")
    if html_path.exists():
        return HTMLResponse(html_path.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>Compliance Agent running. Place index.html in static/</h1>")


app.mount("/static", StaticFiles(directory="static"), name="static")


# ── Helpers ──────────────────────────────────────────────────────────────────

def _doc_to_dict(doc: Document, include_raw: bool = False) -> dict:
    d = {
        "id": doc.id,
        "filename": doc.filename,
        "file_type": doc.file_type,
        "country": doc.country,
        "issuing_body": doc.issuing_body,
        "document_type": doc.document_type,
        "title": doc.title,
        "issue_date": doc.issue_date,
        "effective_date": doc.effective_date,
        "expiry_date": doc.expiry_date,
        "review_date": doc.review_date,
        "industries": doc.industries or [],
        "topics": doc.topics or [],
        "references": doc.references or [],
        "summary": doc.summary,
        "key_requirements": doc.key_requirements or [],
        "status": doc.status,
        "error_message": doc.error_message,
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
        "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
    }
    if include_raw:
        d["raw_content"] = doc.raw_content
    return d


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
