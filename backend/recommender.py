import pandas as pd
import numpy as np
import ast
from sqlalchemy import or_
from sklearn.metrics.pairwise import cosine_similarity
from database import SessionLocal, engine
import models

def get_popular_books_by_genres(genres, page=1, limit=20):
    """
    Cold start/Genre view: Query directly from SQLite.
    """
    db = SessionLocal()
    query = db.query(models.Book)
    
    if genres:
        conditions = [models.Book.genres.like(f"%{g}%") for g in genres]
        query = query.filter(or_(*conditions))
        
    query = query.order_by(models.Book.average_rating.desc())
    total = query.count()
    
    start_idx = (page - 1) * limit
    books = query.offset(start_idx).limit(limit).all()
    
    result = []
    for b in books:
        try:
            genres_list = ast.literal_eval(b.genres) if b.genres else []
        except:
            genres_list = []
        result.append({
            "book_id": b.book_id,
            "title": b.title,
            "image_url": b.image_url,
            "authors": b.authors,
            "genres": genres_list,
            "average_rating": b.average_rating,
            "ratings_count": b.ratings_count
        })
        
    db.close()
    return {
        "books": result,
        "total": total,
        "page": page,
        "limit": limit,
        "total_pages": (total + limit - 1) // limit if total > 0 else 1
    }

def get_similar_books(book_id, top_n=10):
    db = SessionLocal()
    book = db.query(models.Book).filter(models.Book.book_id == book_id).first()
    if not book:
        db.close()
        return []
        
    try:
        book_genres = ast.literal_eval(book.genres) if book.genres else []
    except:
        book_genres = []
        
    if not book.similar_books:
        db.close()
        return _fetch_popular_fallback(book_genres, book_id, top_n)
        
    try:
        similar_ids = ast.literal_eval(book.similar_books)
        similar_ids = [int(sid) for sid in similar_ids]
    except:
        similar_ids = []
        
    if not similar_ids:
        db.close()
        return _fetch_popular_fallback(book_genres, book_id, top_n)
        
    similar_books = db.query(models.Book).filter(models.Book.book_id.in_(similar_ids)).limit(top_n).all()
    
    result = []
    for b in similar_books:
        result.append({
            "book_id": b.book_id, 
            "title": b.title, 
            "image_url": b.image_url, 
            "authors": b.authors, 
            "genres": ast.literal_eval(b.genres) if b.genres else [],
            "average_rating": b.average_rating,
            "ratings_count": b.ratings_count
        })
        
    db.close()
    if not result:
        return _fetch_popular_fallback(book_genres, book_id, top_n)
        
    return result

def _fetch_popular_fallback(genres, exclude_book_id, top_n):
    if not genres:
        return []
    recs = get_popular_books_by_genres(genres, page=1, limit=top_n + 1)
    sim_books = [b for b in recs['books'] if b['book_id'] != exclude_book_id][:top_n]
    return sim_books


def get_collaborative_filtering_recs(user_id: int, page=1, limit=20):
    """
    CF Dựa trên Database thật
    """
    top_n_overall = 100 
    db = SessionLocal()
    user_ratings_db = db.query(models.UserRating).filter(models.UserRating.user_id == user_id).all()
    
    if not user_ratings_db:
        db.close()
        return {"books": [], "total": 0, "page": page, "limit": limit, "total_pages": 1}
        
    # Lấy sample reviews từ Database (Để tránh quá tải RAM, lấy 1 triệu dòng mới nhất)
    # Vì project test thường ít dòng nên sẽ lấy hết bảng user_ratings hiện có.
    # Trong môi trường production, có thể dùng Implicit Alternating Least Squares (ALS) model pre-trained.
    reviews_df = pd.read_sql("SELECT user_id, book_id, rating FROM user_ratings", con=engine)
    db.close()
    
    user_ratings = [{"book_id": r.book_id, "rating": r.rating} for r in user_ratings_db]
    
    if len(reviews_df) < 5 or len(reviews_df['user_id'].unique()) < 2:
        return _cf_fallback(user_ratings, page, limit, top_n_overall)
        
    # Chạy CF
    book_counts = reviews_df['book_id'].value_counts()
    popular_books = book_counts[book_counts >= 1].index # Trong test DB có thể chỉ cần >= 1
    combined_df = reviews_df[reviews_df['book_id'].isin(popular_books)]
    
    try:
        pivot_df = combined_df.pivot_table(index='user_id', columns='book_id', values='rating').fillna(0)
    except Exception as e:
        print(f"Pivot error: {e}")
        return _cf_fallback(user_ratings, page, limit, top_n_overall)
        
    if user_id not in pivot_df.index:
        return _cf_fallback(user_ratings, page, limit, top_n_overall)
        
    user_sim = cosine_similarity(pivot_df)
    user_sim_df = pd.DataFrame(user_sim, index=pivot_df.index, columns=pivot_df.index)
    
    similar_users = user_sim_df[user_id].sort_values(ascending=False)[1:10]
    
    rec_scores = {}
    session_user_ratings = pivot_df.loc[user_id]
    
    for other_user, sim_score in similar_users.items():
        if sim_score <= 0:
            continue
            
        other_user_ratings = pivot_df.loc[other_user]
        
        for book_id, rating in other_user_ratings.items():
            if session_user_ratings[book_id] == 0 and rating > 3: 
                if book_id not in rec_scores:
                    rec_scores[book_id] = 0
                rec_scores[book_id] += sim_score * rating
                
    sorted_recs = sorted(rec_scores.items(), key=lambda x: x[1], reverse=True)[:top_n_overall]
    rec_book_ids = [int(book_id) for book_id, score in sorted_recs]
    
    if not rec_book_ids:
        return _cf_fallback(user_ratings, page, limit, top_n_overall)
        
    # Fetch details directly from DB
    db = SessionLocal()
    rec_books_db = db.query(models.Book).filter(models.Book.book_id.in_(rec_book_ids)).all()
    db.close()
    
    # Sort them back as per rec_scores order
    book_dict = {b.book_id: b for b in rec_books_db}
    ordered_books = []
    for bid in rec_book_ids:
        if bid in book_dict:
            b = book_dict[bid]
            try:
                g_list = ast.literal_eval(b.genres) if b.genres else []
            except:
                g_list = []
            ordered_books.append({
                "book_id": b.book_id,
                "title": b.title,
                "image_url": b.image_url,
                "authors": b.authors,
                "genres": g_list,
                "average_rating": b.average_rating,
                "ratings_count": b.ratings_count
            })
            
    total_items = len(ordered_books)
    start_idx = (page - 1) * limit
    end_idx = start_idx + limit
    paginated = ordered_books[start_idx:end_idx]
    
    return {
        "books": paginated,
        "total": total_items,
        "page": page,
        "limit": limit,
        "total_pages": (total_items + limit - 1) // limit if total_items > 0 else 1
    }

def _cf_fallback(user_ratings, page, limit, top_n):
    high_rated = [r for r in user_ratings if r['rating'] >= 4]
    if not high_rated:
        high_rated = user_ratings
        
    all_recs = []
    for r in high_rated:
        recs = get_similar_books(r['book_id'], top_n=50)
        all_recs.extend(recs)
        
    unique_recs = {r['book_id']: r for r in all_recs}
    books = list(unique_recs.values())[:top_n]
    
    if not books:
        db = SessionLocal()
        rated_book_ids = [r['book_id'] for r in user_ratings]
        rated_books_db = db.query(models.Book).filter(models.Book.book_id.in_(rated_book_ids)).all()
        db.close()
        
        all_genres = set()
        for b in rated_books_db:
            try:
                glist = ast.literal_eval(b.genres) if b.genres else []
            except:
                glist = []
            all_genres.update(glist)
            
        if all_genres:
            genre_recs = get_popular_books_by_genres(list(all_genres), page=1, limit=top_n + len(rated_book_ids))
            books = [b for b in genre_recs['books'] if b['book_id'] not in rated_book_ids][:top_n]
            
    total_items = len(books)
    start_idx = (page - 1) * limit
    end_idx = start_idx + limit
    paginated_books = books[start_idx:end_idx]
    
    return {
        "books": paginated_books,
        "total": total_items,
        "page": page,
        "limit": limit,
        "total_pages": (total_items + limit - 1) // limit if total_items > 0 else 1
    }
