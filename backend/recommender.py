import os
import sys
import pickle
import pandas as pd
import numpy as np
import ast
import threading
from sqlalchemy import or_
from sklearn.metrics.pairwise import cosine_similarity
from database import SessionLocal, engine
import models

# ---------------------------------------------------------------------------
# DL MODEL CACHE
# ---------------------------------------------------------------------------
_dl_model_cache = None
_dl_model_ready = False

class RecommendationEngine:
    def __init__(self, model, user_encoder, book_encoder, ratings_df, comic_info_df):
        self.model = model
        self.user_encoder = user_encoder
        self.book_encoder = book_encoder
        self.ratings_df = ratings_df
        self.comic_info_df = comic_info_df

    def recommend_comics(self, user_id, num_recommendations=5):
        try:
            user_id_encoded = self.user_encoder.transform([user_id])[0]
        except ValueError:
            return []

        user_rated_books = set(
            self.ratings_df[self.ratings_df['user_id'] == user_id]['book_id'].unique()
        )
        
        # Chỉ duyệt trong tập book_encoder.classes_ để đảm bảo transform 100% hợp lệ
        known_books = self.book_encoder.classes_
        unrated_books = np.setdiff1d(known_books, list(user_rated_books))

        if len(unrated_books) == 0:
            return []

        # ==== TỐI ƯU 1: Candidate Generation ====
        # Thay vì predict điểm cho đến 50.000 cuốn gây độ trễ, ta chọn random 1500 cuốn 
        # (hoặc top trend của DB) chưa đọc để đẩy vào Predict
        if len(unrated_books) > 1500:
            unrated_books = np.random.choice(unrated_books, size=1500, replace=False)

        # ==== TỐI ƯU 2: Vectorize Transform 1 lần duy nhất thay vì Vòng lặp For ====
        try:
            # Transform cực nhanh một mảng lớn ngay lập tức
            books_encoded = self.book_encoder.transform(unrated_books)
            
            user_input = np.full(len(books_encoded), user_id_encoded, dtype=np.int32)
            item_input = np.array(books_encoded, dtype=np.int32)
            
            preds = self.model.predict([user_input, item_input], batch_size=2048, verbose=0)
            
            predictions = list(zip(unrated_books, preds.flatten()))
            
            predictions.sort(key=lambda x: x[1], reverse=True)
            recommended_books = [int(book) for book, _ in predictions[:num_recommendations]]
            return recommended_books
        except Exception as e:
            print(f"[RecommendationEngine] Prediction error: {e}")
            return []

def _load_dl_model():
    global _dl_model_cache, _dl_model_ready
    print("[DL Cache] Đang load ncf_lstm_recommender.pkl (~1.8GB)...")
    try:
        import __main__
        if not hasattr(__main__, 'RecommendationEngine'):
            __main__.RecommendationEngine = RecommendationEngine
        
        # Patch for Pickle failing to find 'NCFLSTMModel' in __main__
        # This usually happens when moving model across environments or Uvicorn reload
        import sys
        if not hasattr(sys.modules['__main__'], 'NCFLSTMModel'):
            try:
                import tensorflow as tf
                class NCFLSTMModel(tf.keras.Model):
                    pass
                setattr(sys.modules['__main__'], 'NCFLSTMModel', NCFLSTMModel)
            except Exception:
                class NCFLSTMModel:
                    pass
                setattr(sys.modules['__main__'], 'NCFLSTMModel', NCFLSTMModel)
            
        model_path = os.path.join(os.path.dirname(__file__), "..", "data", "ncf_lstm_recommender.pkl")
        
        with open(model_path, 'rb') as f:
            model_package = pickle.load(f)
            
        with _cache_lock:
            _dl_model_cache = model_package.get('recommender')
            _dl_model_ready = True
        print("[DL Cache] Xong! Đã load mô hình NCF-LSTM thành công.")
    except Exception as e:
        print(f"[DL Cache] Lỗi khi load DL model: {e}")
        with _cache_lock:
            _dl_model_ready = False

# ---------------------------------------------------------------------------
# STARTUP CACHE — load historical_interactions một lần khi server khởi động
# ---------------------------------------------------------------------------
_hist_cache: pd.DataFrame = pd.DataFrame(columns=["user_id", "book_id", "rating"])
_cache_ready = False
_cache_lock = threading.Lock()

def _load_historical_cache():
    """Chạy trong background thread khi server start."""
    global _hist_cache, _cache_ready
    print("[Cache] Đang load historical_interactions (300k rows)...")
    try:
        df = pd.read_sql(
            "SELECT user_id, book_id, rating FROM historical_interactions WHERE rating > 0 LIMIT 300000",
            con=engine
        )
        df["user_id"] = df["user_id"].astype(str)
        df["book_id"] = df["book_id"].astype(int)
        with _cache_lock:
            _hist_cache = df
            _cache_ready = True
        print(f"[Cache] Xong! Đã load {len(df):,} rows vào RAM.")
    except Exception as e:
        print(f"[Cache] Lỗi khi load historical_interactions: {e}")
        with _cache_lock:
            _cache_ready = True  # vẫn đánh dấu ready để không block mãi

def init_cache():
    """Gọi hàm này trong lifespan của FastAPI để load cache khi startup."""
    t = threading.Thread(target=_load_historical_cache, daemon=True)
    t.start()
    
    t2 = threading.Thread(target=_load_dl_model, daemon=True)
    t2.start()

def get_hist_cache() -> pd.DataFrame:
    with _cache_lock:
        return _hist_cache.copy()


# ---------------------------------------------------------------------------
# COLD START / GENRE
# ---------------------------------------------------------------------------
def get_popular_books_by_genres(genres, page=1, limit=20):
    """Cold start/Genre view: Query directly from SQLite."""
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

def get_trending_books(limit=20):
    """Trending view: Sort by highest ratings_count followed by average_rating."""
    db = SessionLocal()
    
    books = db.query(models.Book).filter(models.Book.ratings_count > 0).order_by(models.Book.ratings_count.desc(), models.Book.average_rating.desc()).limit(limit).all()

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
        "total": limit,
        "page": 1,
        "limit": limit,
        "total_pages": 1
    }


# ---------------------------------------------------------------------------
# ITEM-BASED
# ---------------------------------------------------------------------------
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
    return [b for b in recs['books'] if b['book_id'] != exclude_book_id][:top_n]


# ---------------------------------------------------------------------------
# COLLABORATIVE FILTERING — dùng cache, không load lại mỗi request
# ---------------------------------------------------------------------------
def get_collaborative_filtering_recs(user_id: int, page=1, limit=20):
    """
    CF kết hợp historical_interactions (từ cache RAM) + user_ratings (web app).
    - Nếu cache chưa sẵn sàng → fallback item-based ngay lập tức.
    - Web user được prefix 'web_' để tránh xung đột ID với historical users.
    """
    top_n_overall = 100
    WEB_USER_ID = f"web_{user_id}"

    # --- Thử nạp từ mô hình DL (NCF-LSTM) trước ---
    if _dl_model_ready and _dl_model_cache is not None:
        try:
            dl_recs = _dl_model_cache.recommend_comics(str(user_id), num_recommendations=top_n_overall)
            if dl_recs:
                db = SessionLocal()
                rec_books_db = db.query(models.Book).filter(models.Book.book_id.in_(dl_recs)).all()
                db.close()
                book_dict = {b.book_id: b for b in rec_books_db}
                ordered_books = []
                for bid in dl_recs:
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
                return {
                    "books": ordered_books[start_idx:end_idx],
                    "total": total_items,
                    "page": page,
                    "limit": limit,
                    "total_pages": (total_items + limit - 1) // limit if total_items > 0 else 1
                }
        except Exception as e:
            print(f"[DL Model] Lỗi khi predict cho user {user_id}: {e}")

    # Fallback
    # --- Lấy ratings của user từ DB ---
    db = SessionLocal()
    user_ratings_db = db.query(models.UserRating).filter(models.UserRating.user_id == user_id).all()
    db.close()

    if not user_ratings_db:
        return {"books": [], "total": 0, "page": page, "limit": limit, "total_pages": 1}

    user_ratings = [{"book_id": r.book_id, "rating": r.rating} for r in user_ratings_db]

    # --- Dùng cache thay vì load lại từ DB ---
    if not _cache_ready:
        print("[CF] Cache chưa sẵn sàng, dùng item-based fallback.")
        return _cf_fallback(user_ratings, page, limit, top_n_overall)

    hist_df = get_hist_cache()

    if hist_df.empty:
        return _cf_fallback(user_ratings, page, limit, top_n_overall)

    # --- Tạo DataFrame cho web user ratings ---
    web_df = pd.DataFrame([
        {"user_id": WEB_USER_ID, "book_id": r["book_id"], "rating": float(r["rating"])}
        for r in user_ratings
    ])

    # === TỐI ƯU CỨU RAM: Tránh sinh ma trận 17GB (34000_users x 67000_books) ===
    # Chỉ bốc ngẫu nhiên một mẫu user lịch sử đủ để tính similarity mà không làm treo máy
    if len(hist_df) > 8000:
        hist_df_sample = hist_df.sample(n=8000, random_state=42)
    else:
        hist_df_sample = hist_df

    # --- Gộp lại ---
    combined_df = pd.concat([hist_df_sample, web_df], ignore_index=True)

    if len(combined_df["user_id"].unique()) < 2:
        return _cf_fallback(user_ratings, page, limit, top_n_overall)

    # --- Pivot table ---
    try:
        pivot_df = combined_df.pivot_table(index="user_id", columns="book_id", values="rating").fillna(0)
    except Exception as e:
        print(f"[CF] Pivot error: {e}")
        return _cf_fallback(user_ratings, page, limit, top_n_overall)

    if WEB_USER_ID not in pivot_df.index:
        return _cf_fallback(user_ratings, page, limit, top_n_overall)

    # --- Cosine Similarity ---
    user_sim = cosine_similarity(pivot_df)
    user_sim_df = pd.DataFrame(user_sim, index=pivot_df.index, columns=pivot_df.index)

    similar_users = user_sim_df[WEB_USER_ID].sort_values(ascending=False)[1:20]

    # --- Tính điểm gợi ý ---
    rec_scores = {}
    session_user_ratings = pivot_df.loc[WEB_USER_ID]
    rated_book_ids = set(int(bid) for bid in session_user_ratings[session_user_ratings > 0].index)

    for other_user, sim_score in similar_users.items():
        if sim_score <= 0:
            continue
        other_user_ratings = pivot_df.loc[other_user]
        for book_id, rating in other_user_ratings.items():
            if int(book_id) not in rated_book_ids and rating > 3:
                rec_scores[int(book_id)] = rec_scores.get(int(book_id), 0) + sim_score * rating

    sorted_recs = sorted(rec_scores.items(), key=lambda x: x[1], reverse=True)[:top_n_overall]
    rec_book_ids = [bid for bid, _ in sorted_recs]

    if not rec_book_ids:
        return _cf_fallback(user_ratings, page, limit, top_n_overall)

    # --- Lấy thông tin sách từ DB ---
    db = SessionLocal()
    rec_books_db = db.query(models.Book).filter(models.Book.book_id.in_(rec_book_ids)).all()
    db.close()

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

    return {
        "books": ordered_books[start_idx:end_idx],
        "total": total_items,
        "page": page,
        "limit": limit,
        "total_pages": (total_items + limit - 1) // limit if total_items > 0 else 1
    }


# ---------------------------------------------------------------------------
# FALLBACK
# ---------------------------------------------------------------------------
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

    return {
        "books": books[start_idx:end_idx],
        "total": total_items,
        "page": page,
        "limit": limit,
        "total_pages": (total_items + limit - 1) // limit if total_items > 0 else 1
    }
