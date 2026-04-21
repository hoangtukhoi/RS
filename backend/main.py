from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List, Optional

from database import engine, Base, get_db
import crud
import models

from data_loader import get_all_genres
from recommender import (
    get_popular_books_by_genres,
    get_similar_books,
    get_collaborative_filtering_recs,
    init_cache,
    get_trending_books,
    start_model_preload_background,
)

Base.metadata.create_all(bind=engine)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Load historical_interactions vào RAM khi server khởi động
    init_cache()
    start_model_preload_background()
    yield

app = FastAPI(title="Book Recommendation API (SQL + Auth)", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], 
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ------------- AUTH SCHEMAS -------------
class UserCreate(BaseModel):
    username: str
    email: str
    password: str

class UserLogin(BaseModel):
    username: str
    password: str

class UserPreferences(BaseModel):
    user_id: int
    genres: List[str]

class RatingCreate(BaseModel):
    user_id: int
    book_id: int
    rating: float

# ------------- PARAMS -------------
class GenreRequest(BaseModel):
    genres: List[str]
    page: Optional[int] = 1
    limit: Optional[int] = 20

class CFRequest(BaseModel):
    user_id: int
    page: Optional[int] = 1
    limit: Optional[int] = 20

# ------------- AUTH ROUTES -------------
@app.post("/register")
def register(user: UserCreate, db: Session = Depends(get_db)):
    db_user = crud.get_user_by_username(db, username=user.username)
    if db_user:
        raise HTTPException(status_code=400, detail="Username already registered")
    
    new_user = crud.create_user(db, user.username, user.email, user.password)
    return {"user_id": new_user.user_id, "username": new_user.username, "preferences": []}

@app.post("/login")
def login(user: UserLogin, db: Session = Depends(get_db)):
    auth_user = crud.authenticate_user(db, user.username, user.password)
    if not auth_user:
        raise HTTPException(status_code=400, detail="Incorrect username or password")
    
    import json
    try:
        prefs = json.loads(auth_user.preferences)
    except:
        prefs = []
        
    return {"user_id": auth_user.user_id, "username": auth_user.username, "preferences": prefs}

@app.post("/preferences")
def update_preferences(prefs: UserPreferences, db: Session = Depends(get_db)):
    user = crud.update_user_preferences(db, prefs.user_id, prefs.genres)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return {"message": "Preferences updated"}

@app.post("/ratings")
def submit_rating(rating: RatingCreate, db: Session = Depends(get_db)):
    db_rating = crud.add_user_rating(db, rating.user_id, rating.book_id, rating.rating)
    return {"message": "Rating saved", "rating_id": db_rating.rating_id}

@app.get("/users/{user_id}/ratings")
def get_user_ratings_api(user_id: int, db: Session = Depends(get_db)):
    ratings = crud.get_user_ratings(db, user_id)
    return {"ratings": [{"book_id": r.book_id, "rating": r.rating} for r in ratings]}

# ------------- RECOMMENDATION ROUTES -------------
@app.get("/")
def read_root():
    return {"message": "Welcome to Book Recommendation API (SQL Version)"}

@app.get("/genres")
def api_get_genres():
    # Cold start genres remain from dataset structure
    genres = get_all_genres()
    return {"genres": genres}

@app.post("/recommend/cold-start")
def api_cold_start(req: GenreRequest):
    recs = get_popular_books_by_genres(req.genres, page=req.page, limit=req.limit)
    return {"recommendations": recs}

class TrendingRequest(BaseModel):
    limit: Optional[int] = 20

@app.post("/recommend/trending")
def api_trending(req: TrendingRequest):
    recs = get_trending_books(limit=req.limit)
    return {"recommendations": recs}

@app.get("/recommend/item/{book_id}")
def api_item_based(book_id: int, db: Session = Depends(get_db)):
    recs = get_similar_books(book_id, top_n=10)
    
    book = db.query(models.Book).filter(models.Book.book_id == book_id).first()
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
        
    import ast
    try:
        glist = ast.literal_eval(book.genres) if book.genres else []
    except:
        glist = []
        
    current_book = {
        "book_id": book.book_id,
        "title": book.title,
        "image_url": book.image_url,
        "authors": book.authors,
        "genres": glist,
        "average_rating": book.average_rating,
        "ratings_count": book.ratings_count,
        "description": book.description
    }
    
    return {
        "book": current_book,
        "recommendations": recs
    }

@app.post("/recommend/collaborative")
def api_collaborative_filtering(req: CFRequest):
    recs = get_collaborative_filtering_recs(req.user_id, page=req.page, limit=req.limit)
    return {"recommendations": recs}
