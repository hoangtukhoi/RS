import ast
import os
import pickle
import threading
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set
import numpy as np
import pandas as pd
from sqlalchemy import or_
from sklearn.metrics.pairwise import cosine_similarity
from database import SessionLocal, engine
import models
HIST_LIMIT = 300000
TOP_N_OVERALL = 100
MODEL_PACKAGE_PATH = os.getenv(
    "MODEL_PACKAGE_PATH",
    "f:/rs_project/data/ncf_lstm_recommender.pkl",
)
# ---------------------------------------------------------------------------
# Startup cache for memory-based fallback
# ---------------------------------------------------------------------------
_hist_cache: pd.DataFrame = pd.DataFrame(columns=["user_id", "book_id", "rating"])
_cache_ready = False
_cache_lock = threading.Lock()
def _load_historical_cache():
    """Load historical_interactions once when the server starts."""
    global _hist_cache, _cache_ready
    print(f"[Cache] Loading historical_interactions ({HIST_LIMIT:,} rows max)...")
    try:
        df = pd.read_sql(
            (
                "SELECT user_id, book_id, rating "
                "FROM historical_interactions "
                "WHERE rating > 0 "
                f"LIMIT {HIST_LIMIT}"
            ),
            con=engine,
        )
        df["user_id"] = df["user_id"].astype(str)
        df["book_id"] = df["book_id"].astype(int)
        df["rating"] = df["rating"].astype(float)
        with _cache_lock:
            _hist_cache = df
            _cache_ready = True
        print(f"[Cache] Ready with {len(df):,} interactions.")
    except Exception as exc:
        print(f"[Cache] Failed to load historical_interactions: {exc}")
        with _cache_lock:
            _cache_ready = True
def init_cache():
    """Called from FastAPI lifespan to warm the fallback cache."""
    threading.Thread(target=_load_historical_cache, daemon=True).start()
def get_hist_cache() -> pd.DataFrame:
    with _cache_lock:
        return _hist_cache.copy()
# ---------------------------------------------------------------------------
# Notebook model compatibility
# ---------------------------------------------------------------------------
_model_package: Optional[Dict[str, Any]] = None
_model_load_attempted = False
_model_load_error: Optional[str] = None
_model_lock = threading.Lock()
_model_preload_thread: Optional[threading.Thread] = None
_model_preload_thread_lock = threading.Lock()
class NCFLSTMModel:
    """Compatibility shim for the pickled training object."""
    def __init__(self, *args, **kwargs):
        self.model = None
    def predict(self, inputs):
        keras_model = getattr(self, "model", None) or getattr(self, "keras_model", None)
        if keras_model is None:
            raise RuntimeError("Loaded NCFLSTMModel does not contain a Keras model.")
        try:
            return keras_model.predict(inputs, verbose=0)
        except TypeError:
            return keras_model.predict(inputs)
class RecommendationEngine:
    """
    Mirror of the inference helper in Model_Usage.ipynb.
    This lets us unpickle the saved `recommender` object and keep the same
    recommendation logic as the notebook when the runtime has the required
    ML dependencies available.
    """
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
            self.ratings_df[self.ratings_df["user_id"] == user_id]["book_id"].unique()
        )
        all_books = self.comic_info_df["book_id"].dropna().unique()
        unrated_books = [book for book in all_books if book not in user_rated_books]
        if not unrated_books:
            return []

        # --- Batched inference (single forward pass for all books) ---
        known_book_classes = set(self.book_encoder.classes_)
        valid_books = [b for b in unrated_books if b in known_book_classes]
        if not valid_books:
            return []

        book_encoded_arr = self.book_encoder.transform(valid_books)
        user_encoded_arr = np.full(len(valid_books), user_id_encoded, dtype=np.int32)
        model_input = [
            user_encoded_arr,
            book_encoded_arr.astype(np.int32),
        ]
        try:
            scores = self.model.predict(model_input, verbose=0).flatten()
        except TypeError:
            scores = self.model.predict(model_input).flatten()

        top_indices = np.argpartition(scores, -min(num_recommendations, len(scores)))[-num_recommendations:]
        top_indices = top_indices[np.argsort(scores[top_indices])[::-1]]
        return [int(valid_books[i]) for i in top_indices]

    def recommend_for_new_user(
        self,
        web_user_ratings: Dict[int, float],
        num_recommendations: int = 100,
        top_k_surrogate: int = 5,
    ) -> List[int]:
        """
        Surrogate User strategy for users not in the training encoder.

        Steps:
        1. Find training users who rated at least one of the same books.
        2. Compute cosine similarity between the new user's rating vector
           and each candidate training user.
        3. Pick the top-k most similar training users (surrogates).
        4. Run NCF/LSTM inference for each surrogate and aggregate results.
        5. Filter out books the web user has already rated.
        """
        if not web_user_ratings:
            return []

        rated_book_ids: Set[int] = set(web_user_ratings.keys())
        # Only keep training users who share at least one rated book
        overlap_df = self.ratings_df[self.ratings_df["book_id"].isin(rated_book_ids)]
        if overlap_df.empty:
            return []

        # Build pivot of candidate users vs the books the web user has rated
        pivot = (
            overlap_df.pivot_table(index="user_id", columns="book_id", values="rating")
            .reindex(columns=list(rated_book_ids))
            .fillna(0)
        )

        web_vec = np.array([web_user_ratings.get(b, 0.0) for b in pivot.columns], dtype=float)
        web_norm = np.linalg.norm(web_vec)
        if web_norm == 0:
            return []

        matrix = pivot.values.astype(float)
        norms = np.linalg.norm(matrix, axis=1)
        norms[norms == 0] = 1e-10
        similarities = matrix.dot(web_vec) / (norms * web_norm)

        k = min(top_k_surrogate, len(similarities))
        top_idx = np.argpartition(similarities, -k)[-k:]
        top_idx = top_idx[np.argsort(similarities[top_idx])[::-1]]

        # Aggregate NCF/LSTM recommendations from all surrogates
        score_accumulator: Dict[int, float] = {}
        for rank, idx in enumerate(top_idx):
            surrogate_id = pivot.index[idx]
            surrogate_sim = float(similarities[idx])
            if surrogate_sim <= 0:
                continue
            surrogate_recs = self.recommend_comics(surrogate_id, num_recommendations)
            weight = surrogate_sim / (rank + 1)  # weight by similarity & rank
            for book_id in surrogate_recs:
                if book_id not in rated_book_ids:
                    score_accumulator[book_id] = score_accumulator.get(book_id, 0.0) + weight

        ranked = sorted(score_accumulator, key=score_accumulator.__getitem__, reverse=True)
        return ranked[:num_recommendations]
class DataLoader:
    pass
class DataPreprocessor:
    pass
class ModelManager:
    pass
class ComicRecommenderPipeline:
    pass
_NOTEBOOK_CLASS_MAP = {
    "NCFLSTMModel": NCFLSTMModel,
    "RecommendationEngine": RecommendationEngine,
    "DataLoader": DataLoader,
    "DataPreprocessor": DataPreprocessor,
    "ModelManager": ModelManager,
    "ComicRecommenderPipeline": ComicRecommenderPipeline,
}
class NotebookCompatUnpickler(pickle.Unpickler):
    """Resolve notebook-defined classes that were pickled from __main__."""
    def find_class(self, module, name):
        if module == "__main__" and name in _NOTEBOOK_CLASS_MAP:
            return _NOTEBOOK_CLASS_MAP[name]
        return super().find_class(module, name)
def _load_notebook_model_package() -> Optional[Dict[str, Any]]:
    global _model_package, _model_load_attempted, _model_load_error
    with _model_lock:
        if _model_load_attempted:
            return _model_package
        _model_load_attempted = True
        if not os.path.exists(MODEL_PACKAGE_PATH):
            _model_load_error = f"Model package not found: {MODEL_PACKAGE_PATH}"
            print(f"[Model] {_model_load_error}")
            return None
        try:
            with open(MODEL_PACKAGE_PATH, "rb") as file_obj:
                loaded = NotebookCompatUnpickler(file_obj).load()
            if isinstance(loaded, dict):
                _model_package = loaded
                print(f"[Model] Loaded notebook package from {MODEL_PACKAGE_PATH}")
            else:
                _model_load_error = "Model package has unexpected format."
                print(f"[Model] {_model_load_error}")
        except Exception as exc:
            _model_load_error = str(exc)
            print(f"[Model] Failed to load notebook package: {exc}")
        return _model_package
def preload_model_package() -> bool:
    """
    Eagerly load the notebook model during backend startup.
    Returns True when the model package is available after preload, otherwise False.
    """
    print("[Startup] Preloading recommendation model package...")
    started_at = time.perf_counter()
    model_package = _load_notebook_model_package()
    elapsed = time.perf_counter() - started_at
    if model_package:
        print(f"[Startup] Recommendation model ready in {elapsed:.1f}s.")
        return True
    error_detail = _model_load_error or "unknown error"
    print(f"[Startup] Recommendation model preload failed after {elapsed:.1f}s: {error_detail}")
    return False
def start_model_preload_background() -> None:
    """
    Start model preload in a background thread so the API can accept requests
    immediately while the heavy model warms up.
    """
    global _model_preload_thread
    with _model_preload_thread_lock:
        if _model_package is not None:
            print("[Startup] Recommendation model already loaded.")
            return
        if _model_preload_thread and _model_preload_thread.is_alive():
            print("[Startup] Recommendation model preload is already running in background.")
            return
        _model_preload_thread = threading.Thread(
            target=preload_model_package,
            name="model-preload",
            daemon=True,
        )
        _model_preload_thread.start()
        print("[Startup] Recommendation model preload started in background.")
# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------
def _parse_literal_list(raw_value) -> List[Any]:
    if raw_value in (None, "", []):
        return []
    if isinstance(raw_value, list):
        return raw_value
    try:
        value = ast.literal_eval(raw_value)
        return value if isinstance(value, list) else []
    except (ValueError, SyntaxError):
        return []
def _serialize_book(book: models.Book, include_description: bool = False) -> Dict[str, Any]:
    payload = {
        "book_id": book.book_id,
        "title": book.title,
        "image_url": book.image_url,
        "authors": book.authors,
        "genres": _parse_literal_list(book.genres),
        "average_rating": book.average_rating,
        "ratings_count": book.ratings_count,
    }
    if include_description:
        payload["description"] = book.description
    return payload
def _paginate_books(books: Sequence[Dict[str, Any]], page: int, limit: int) -> Dict[str, Any]:
    total_items = len(books)
    start_idx = max(page - 1, 0) * limit
    end_idx = start_idx + limit
    return {
        "books": list(books[start_idx:end_idx]),
        "total": total_items,
        "page": page,
        "limit": limit,
        "total_pages": (total_items + limit - 1) // limit if total_items > 0 else 1,
    }
def _fetch_books_by_ids(book_ids: Iterable[int]) -> List[Dict[str, Any]]:
    ordered_ids: List[int] = []
    seen: Set[int] = set()
    for book_id in book_ids:
        try:
            normalized_id = int(book_id)
        except (TypeError, ValueError):
            continue
        if normalized_id not in seen:
            seen.add(normalized_id)
            ordered_ids.append(normalized_id)
    if not ordered_ids:
        return []
    db = SessionLocal()
    try:
        rows = db.query(models.Book).filter(models.Book.book_id.in_(ordered_ids)).all()
    finally:
        db.close()
    book_map = {row.book_id: row for row in rows}
    return [_serialize_book(book_map[book_id]) for book_id in ordered_ids if book_id in book_map]
def _resolve_model_user_candidates(user_id: int, user: Optional[models.User]) -> List[str]:
    raw_candidates = [
        str(user_id),
        getattr(user, "username", None) if user else None,
        getattr(user, "email", None) if user else None,
    ]
    candidates: List[str] = []
    seen: Set[str] = set()
    for candidate in raw_candidates:
        if candidate is None:
            continue
        normalized = str(candidate).strip()
        if normalized and normalized not in seen:
            seen.add(normalized)
            candidates.append(normalized)
    return candidates
def _try_notebook_model_recs(
    user_id: int,
    user: Optional[models.User],
    rated_book_ids: Set[int],
    page: int,
    limit: int,
    user_ratings: Optional[List[Dict]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Try notebook-style model inference.
    Path 1 (direct): user ID / username / email exists in the training encoder.
    Path 2 (surrogate): find the most similar training user and use them as proxy.
    """
    model_package = _load_notebook_model_package()
    if not model_package:
        return None
    recommender = model_package.get("recommender")
    if recommender is None or not hasattr(recommender, "recommend_comics"):
        return None

    recommendation_ids: List[int] = []

    # --- Path 1: Direct lookup ---
    for candidate_user_id in _resolve_model_user_candidates(user_id, user):
        try:
            raw_ids = recommender.recommend_comics(candidate_user_id, TOP_N_OVERALL)
        except Exception:
            continue
        filtered_ids = [
            int(bid) for bid in (raw_ids or [])
            if _safe_int(bid) is not None and _safe_int(bid) not in rated_book_ids
        ]
        if filtered_ids:
            recommendation_ids = filtered_ids
            print(f"[Model] Direct lookup hit for user {user_id}.")
            break

    # --- Path 2: Surrogate user (for new web users not in encoder) ---
    if not recommendation_ids and user_ratings and hasattr(recommender, "recommend_for_new_user"):
        web_ratings_map: Dict[int, float] = {
            r["book_id"]: r["rating"] for r in user_ratings
            if r.get("rating", 0) > 0
        }
        if web_ratings_map:
            try:
                raw_ids = recommender.recommend_for_new_user(
                    web_ratings_map, num_recommendations=TOP_N_OVERALL
                )
                recommendation_ids = [
                    int(bid) for bid in (raw_ids or []) if bid not in rated_book_ids
                ]
                if recommendation_ids:
                    print(f"[Model] Surrogate user path used for new user {user_id}.")
            except Exception as exc:
                print(f"[Model] Surrogate path error: {exc}")

    if not recommendation_ids:
        return None
    books = _fetch_books_by_ids(recommendation_ids)
    return _paginate_books(books, page, limit) if books else None

def _safe_int(value) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
# ---------------------------------------------------------------------------
# Cold start / genre / trending
# ---------------------------------------------------------------------------
def get_popular_books_by_genres(genres, page=1, limit=20):
    db = SessionLocal()
    try:
        query = db.query(models.Book)
        if genres:
            conditions = [models.Book.genres.like(f"%{genre}%") for genre in genres]
            query = query.filter(or_(*conditions))
        query = query.order_by(models.Book.average_rating.desc())
        total = query.count()
        books = query.offset((page - 1) * limit).limit(limit).all()
        serialized = [_serialize_book(book) for book in books]
    finally:
        db.close()
    return {
        "books": serialized,
        "total": total,
        "page": page,
        "limit": limit,
        "total_pages": (total + limit - 1) // limit if total > 0 else 1,
    }
def get_trending_books(limit=20):
    db = SessionLocal()
    try:
        books = (
            db.query(models.Book)
            .filter(models.Book.ratings_count > 0)
            .order_by(models.Book.ratings_count.desc(), models.Book.average_rating.desc())
            .limit(limit)
            .all()
        )
        serialized = [_serialize_book(book) for book in books]
    finally:
        db.close()
    return {
        "books": serialized,
        "total": len(serialized),
        "page": 1,
        "limit": limit,
        "total_pages": 1,
    }
# ---------------------------------------------------------------------------
# Item-based
# ---------------------------------------------------------------------------
def get_similar_books(book_id, top_n=10):
    db = SessionLocal()
    try:
        book = db.query(models.Book).filter(models.Book.book_id == book_id).first()
        if not book:
            return []
        book_genres = _parse_literal_list(book.genres)
        similar_ids = _parse_literal_list(book.similar_books)
        similar_ids = [int(similar_id) for similar_id in similar_ids if str(similar_id).isdigit()]
    finally:
        db.close()
    if not similar_ids:
        return _fetch_popular_fallback(book_genres, book_id, top_n)
    ordered_books = _fetch_books_by_ids(similar_ids)
    result = [book_payload for book_payload in ordered_books if book_payload["book_id"] != book_id][:top_n]
    return result or _fetch_popular_fallback(book_genres, book_id, top_n)
def _fetch_popular_fallback(genres, exclude_book_id, top_n):
    if not genres:
        return []
    recs = get_popular_books_by_genres(genres, page=1, limit=top_n + 1)
    return [book for book in recs["books"] if book["book_id"] != exclude_book_id][:top_n]
# ---------------------------------------------------------------------------
# Collaborative / personalized recommendations
# ---------------------------------------------------------------------------
def get_collaborative_filtering_recs(user_id: int, page=1, limit=20):
    """
    Personalized recommendations with two layers:
    1. Try the notebook's NCF/LSTM inference if the saved model can recognize the user.
    2. Fall back to the current web-app-friendly memory-based CF + item-based fallback.
    This keeps the backend aligned with Model_Usage.ipynb without breaking the web flow
    for users that do not exist in the training-time user encoder.
    """
    db = SessionLocal()
    try:
        user = db.query(models.User).filter(models.User.user_id == user_id).first()
        user_ratings_db = (
            db.query(models.UserRating)
            .filter(models.UserRating.user_id == user_id)
            .all()
        )
    finally:
        db.close()
    rated_book_ids = {int(rating.book_id) for rating in user_ratings_db}
    user_ratings = [
        {"book_id": int(rating.book_id), "rating": float(rating.rating)}
        for rating in user_ratings_db
    ]
    model_recs = _try_notebook_model_recs(user_id, user, rated_book_ids, page, limit, user_ratings)
    if model_recs:
        return model_recs
    if not user_ratings_db:
        return {"books": [], "total": 0, "page": page, "limit": limit, "total_pages": 1}

    if not _cache_ready:
        print("[CF] Historical cache not ready, using item-based fallback.")
        return _cf_fallback(user_ratings, page, limit, TOP_N_OVERALL)
    hist_df = get_hist_cache()
    if hist_df.empty:
        return _cf_fallback(user_ratings, page, limit, TOP_N_OVERALL)
    web_user_id = f"web_{user_id}"
    web_df = pd.DataFrame(
        [
            {"user_id": web_user_id, "book_id": rating["book_id"], "rating": rating["rating"]}
            for rating in user_ratings
        ]
    )
    combined_df = pd.concat([hist_df, web_df], ignore_index=True)
    if len(combined_df["user_id"].unique()) < 2:
        return _cf_fallback(user_ratings, page, limit, TOP_N_OVERALL)
    try:
        pivot_df = (
            combined_df.pivot_table(index="user_id", columns="book_id", values="rating")
            .fillna(0)
        )
    except Exception as exc:
        print(f"[CF] Pivot error: {exc}")
        return _cf_fallback(user_ratings, page, limit, TOP_N_OVERALL)
    if web_user_id not in pivot_df.index:
        return _cf_fallback(user_ratings, page, limit, TOP_N_OVERALL)

    # --- Tính similarity chỉ cho web_user vs tất cả user khác (O(N) thay vì O(N²)) ---
    matrix = pivot_df.values  # numpy array
    web_idx = pivot_df.index.get_loc(web_user_id)
    web_vec = matrix[web_idx]
    other_matrix = np.delete(matrix, web_idx, axis=0)
    other_index = pivot_df.index.delete(web_idx)

    web_norm = np.linalg.norm(web_vec)
    if web_norm == 0:
        return _cf_fallback(user_ratings, page, limit, TOP_N_OVERALL)

    other_norms = np.linalg.norm(other_matrix, axis=1)
    other_norms[other_norms == 0] = 1e-10  # tránh chia cho 0
    sim_scores = other_matrix.dot(web_vec) / (other_norms * web_norm)

    top20_idx = np.argpartition(sim_scores, -min(20, len(sim_scores)))[-min(20, len(sim_scores)):]
    top20_idx = top20_idx[np.argsort(sim_scores[top20_idx])[::-1]]

    rec_scores: Dict[int, float] = {}
    rated_book_ids_cf = {
        int(book_id) for book_id in pivot_df.columns[web_vec > 0]
    }
    for idx in top20_idx:
        sim_score = float(sim_scores[idx])
        if sim_score <= 0:
            continue
        other_user_ratings = other_matrix[idx]
        for col_pos, rating in enumerate(other_user_ratings):
            if rating > 3:
                book_id = int(pivot_df.columns[col_pos])
                if book_id not in rated_book_ids_cf:
                    rec_scores[book_id] = rec_scores.get(book_id, 0.0) + sim_score * float(rating)
    ranked_ids = [book_id for book_id, _ in sorted(rec_scores.items(), key=lambda item: item[1], reverse=True)]
    if not ranked_ids:
        return _cf_fallback(user_ratings, page, limit, TOP_N_OVERALL)
    books = _fetch_books_by_ids(ranked_ids[:TOP_N_OVERALL])
    return _paginate_books(books, page, limit) if books else _cf_fallback(user_ratings, page, limit, TOP_N_OVERALL)
# ---------------------------------------------------------------------------
# Fallback
# ---------------------------------------------------------------------------
def _cf_fallback(user_ratings, page, limit, top_n):
    high_rated = [rating for rating in user_ratings if rating["rating"] >= 4]
    if not high_rated:
        high_rated = user_ratings
    all_recs: List[Dict[str, Any]] = []
    for rating in high_rated:
        all_recs.extend(get_similar_books(rating["book_id"], top_n=50))
    unique_recs = {rec["book_id"]: rec for rec in all_recs}
    books = list(unique_recs.values())[:top_n]
    if not books:
        rated_book_ids = [rating["book_id"] for rating in user_ratings]
        db = SessionLocal()
        try:
            rated_books = (
                db.query(models.Book)
                .filter(models.Book.book_id.in_(rated_book_ids))
                .all()
            )
        finally:
            db.close()
        all_genres = set()
        for book in rated_books:
            all_genres.update(_parse_literal_list(book.genres))
        if all_genres:
            genre_recs = get_popular_books_by_genres(
                list(all_genres),
                page=1,
                limit=top_n + len(rated_book_ids),
            )
            books = [
                book for book in genre_recs["books"] if book["book_id"] not in rated_book_ids
            ][:top_n]
    return _paginate_books(books, page, limit)