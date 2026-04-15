from sqlalchemy import Column, Integer, String, Float, ForeignKey, DateTime
from sqlalchemy.orm import relationship
from database import Base
import datetime

class User(Base):
    __tablename__ = "users"
    user_id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    username = Column(String, unique=True, index=True)
    email = Column(String, unique=True, index=True)
    password_hash = Column(String)
    preferences = Column(String, default="[]") # JSON string
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

class Book(Base):
    __tablename__ = "books"
    book_id = Column(Integer, primary_key=True, index=True)
    title = Column(String, index=True)
    image_url = Column(String)
    authors = Column(String)
    genres = Column(String)
    average_rating = Column(Float)
    ratings_count = Column(Integer)
    similar_books = Column(String)
    description = Column(String)

class UserRating(Base):
    __tablename__ = "user_ratings"
    rating_id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.user_id"))
    book_id = Column(Integer, ForeignKey("books.book_id"))
    rating = Column(Float)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
