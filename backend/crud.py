from sqlalchemy.orm import Session
import models
import hashlib
import json

def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()

def get_user_by_username(db: Session, username: str):
    return db.query(models.User).filter(models.User.username == username).first()

def create_user(db: Session, username: str, email: str, password: str, preferences: list = []):
    hashed_password = hash_password(password)
    db_user = models.User(
        username=username, 
        email=email, 
        password_hash=hashed_password,
        preferences=json.dumps(preferences)
    )
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return db_user

def authenticate_user(db: Session, username: str, password: str):
    user = get_user_by_username(db, username)
    if not user:
        return None
    if user.password_hash != hash_password(password):
        return None
    return user

def update_user_preferences(db: Session, user_id: int, preferences: list):
    user = db.query(models.User).filter(models.User.user_id == user_id).first()
    if user:
        user.preferences = json.dumps(preferences)
        db.commit()
        db.refresh(user)
    return user

def get_user_ratings(db: Session, user_id: int):
    return db.query(models.UserRating).filter(models.UserRating.user_id == user_id).all()

def add_user_rating(db: Session, user_id: int, book_id: int, rating: float):
    existing_rating = db.query(models.UserRating).filter(
        models.UserRating.user_id == user_id,
        models.UserRating.book_id == book_id
    ).first()
    
    book = db.query(models.Book).filter(models.Book.book_id == book_id).first()
    if not book:
        return None
        
    current_avg = book.average_rating or 0.0
    current_count = book.ratings_count or 0
    
    if existing_rating:
        old_rating = existing_rating.rating
        existing_rating.rating = rating
        
        if current_count > 0:
            new_avg = ((current_avg * current_count) - old_rating + rating) / current_count
        else:
            new_avg = rating
        book.average_rating = round(new_avg, 4)

        # Explicitly mark both objects as dirty so SQLAlchemy flushes them
        db.add(existing_rating)
        db.add(book)
        db.commit()
        db.refresh(existing_rating)
        return existing_rating
        
    db_rating = models.UserRating(user_id=user_id, book_id=book_id, rating=rating)
    db.add(db_rating)
    
    new_avg = ((current_avg * current_count) + rating) / (current_count + 1)
    book.average_rating = round(new_avg, 4)
    book.ratings_count = current_count + 1
    
    # Explicitly mark book as dirty
    db.add(book)
    db.commit()
    db.refresh(db_rating)
    return db_rating
