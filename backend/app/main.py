"""FastAPI application: REST API + static frontend for the Wishlist app."""
import os
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func
from sqlalchemy.orm import Session

from . import models, schemas
from .database import Base, engine, get_db, wait_for_db

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(
    title="Wishlist API",
    description="A professional purchase wishlist manager.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup() -> None:
    wait_for_db()
    Base.metadata.create_all(bind=engine)
    _seed_if_empty()


def _seed_if_empty() -> None:
    """Add a few sample items on the very first launch so the UI isn't empty."""
    from .database import SessionLocal

    db = SessionLocal()
    try:
        if db.query(models.Item).count() > 0:
            return
        samples = [
            models.Item(
                name="Sony WH-1000XM5",
                description="Auriculares con cancelación de ruido líder del mercado.",
                price=379.0,
                currency="EUR",
                url="https://www.sony.com",
                image_url="https://images.unsplash.com/photo-1618366712010-f4ae9c647dcb?w=800&q=80",
                category="Tecnología",
                priority="alta",
            ),
            models.Item(
                name="Kindle Paperwhite",
                description="Lector de libros electrónicos con luz cálida.",
                price=169.99,
                currency="EUR",
                url="https://www.amazon.com",
                image_url="https://images.unsplash.com/photo-1592434134753-a70baf7979d5?w=800&q=80",
                category="Lectura",
                priority="media",
            ),
            models.Item(
                name="Zapatillas running",
                description="Para empezar a correr los fines de semana.",
                price=120.0,
                currency="EUR",
                image_url="https://images.unsplash.com/photo-1542291026-7eec264c27ff?w=800&q=80",
                category="Deporte",
                priority="baja",
                purchased=True,
            ),
        ]
        db.add_all(samples)
        db.commit()
    finally:
        db.close()


# ----------------------------- API routes ----------------------------------

@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/items", response_model=list[schemas.ItemOut])
def list_items(
    db: Session = Depends(get_db),
    category: str | None = Query(None),
    priority: str | None = Query(None),
    purchased: bool | None = Query(None),
    search: str | None = Query(None),
    sort: str = Query("recent"),
):
    query = db.query(models.Item)
    if category:
        query = query.filter(models.Item.category == category)
    if priority:
        query = query.filter(models.Item.priority == priority)
    if purchased is not None:
        query = query.filter(models.Item.purchased == purchased)
    if search:
        like = f"%{search}%"
        query = query.filter(models.Item.name.ilike(like))

    order = {
        "recent": models.Item.created_at.desc(),
        "oldest": models.Item.created_at.asc(),
        "price_desc": models.Item.price.desc(),
        "price_asc": models.Item.price.asc(),
        "name": models.Item.name.asc(),
    }.get(sort, models.Item.created_at.desc())

    return query.order_by(order).all()


@app.post("/api/items", response_model=schemas.ItemOut, status_code=201)
def create_item(payload: schemas.ItemCreate, db: Session = Depends(get_db)):
    item = models.Item(**payload.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@app.get("/api/items/{item_id}", response_model=schemas.ItemOut)
def get_item(item_id: int, db: Session = Depends(get_db)):
    item = db.get(models.Item, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Item no encontrado")
    return item


@app.put("/api/items/{item_id}", response_model=schemas.ItemOut)
def update_item(item_id: int, payload: schemas.ItemUpdate, db: Session = Depends(get_db)):
    item = db.get(models.Item, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Item no encontrado")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(item, key, value)
    db.commit()
    db.refresh(item)
    return item


@app.patch("/api/items/{item_id}/toggle", response_model=schemas.ItemOut)
def toggle_purchased(item_id: int, db: Session = Depends(get_db)):
    item = db.get(models.Item, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Item no encontrado")
    item.purchased = not item.purchased
    db.commit()
    db.refresh(item)
    return item


@app.delete("/api/items/{item_id}", status_code=204)
def delete_item(item_id: int, db: Session = Depends(get_db)):
    item = db.get(models.Item, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Item no encontrado")
    db.delete(item)
    db.commit()
    return None


@app.get("/api/stats", response_model=schemas.Stats)
def stats(db: Session = Depends(get_db)):
    total_items = db.query(func.count(models.Item.id)).scalar() or 0
    purchased_items = (
        db.query(func.count(models.Item.id))
        .filter(models.Item.purchased.is_(True))
        .scalar()
        or 0
    )
    total_value = db.query(func.coalesce(func.sum(models.Item.price), 0.0)).scalar() or 0.0
    purchased_value = (
        db.query(func.coalesce(func.sum(models.Item.price), 0.0))
        .filter(models.Item.purchased.is_(True))
        .scalar()
        or 0.0
    )
    cat_rows = (
        db.query(models.Item.category, func.count(models.Item.id))
        .group_by(models.Item.category)
        .all()
    )
    return schemas.Stats(
        total_items=total_items,
        purchased_items=purchased_items,
        pending_items=total_items - purchased_items,
        total_value=round(total_value, 2),
        pending_value=round(total_value - purchased_value, 2),
        purchased_value=round(purchased_value, 2),
        categories={c: n for c, n in cat_rows},
    )


# ----------------------------- Static frontend ------------------------------

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/")
    def index():
        return FileResponse(STATIC_DIR / "index.html")
