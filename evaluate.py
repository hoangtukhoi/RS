# -*- coding: utf-8 -*-
"""
===========================================================
  Evaluate Recommendation System
  Run: python evaluate.py
  
  Metrics: Precision@K, Recall@K, Hit Rate@K, MRR@K, NDCG@K
===========================================================
"""

import sys
import io
import pandas as pd
import numpy as np
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy import create_engine
import ast
import time
import warnings
warnings.filterwarnings("ignore")

# Fix Windows console encoding
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

# ======================== CONFIG ========================
DB_PATH = "sqlite:///f:/rs_project/data/merged_database.db"
K_VALUES = [5, 10, 20]
TEST_RATIO = 0.2
MIN_RATINGS_PER_USER = 5
MAX_USERS_EVAL = 200
HIST_LIMIT = 300000
SIMILAR_THRESHOLD = 0
TOP_SIMILAR_USERS = 20
RATING_THRESHOLD = 3


def load_data():
    print("=" * 60)
    print("  EVALUATE RECOMMENDATION SYSTEM")
    print("=" * 60)
    
    engine = create_engine(DB_PATH, connect_args={"check_same_thread": False})
    
    print("\n[1/6] Loading historical_interactions...")
    hist_df = pd.read_sql(
        f"SELECT user_id, book_id, rating FROM historical_interactions WHERE rating > 0 LIMIT {HIST_LIMIT}",
        con=engine
    )
    hist_df["user_id"] = hist_df["user_id"].astype(str)
    hist_df["book_id"] = hist_df["book_id"].astype(int)
    hist_df["rating"] = hist_df["rating"].astype(float)
    print(f"    -> Loaded {len(hist_df):,} interactions")
    print(f"    -> {hist_df['user_id'].nunique():,} users, {hist_df['book_id'].nunique():,} books")
    
    print("\n[2/6] Loading books...")
    books_df = pd.read_sql("SELECT book_id, genres, similar_books FROM books", con=engine)
    print(f"    -> Loaded {len(books_df):,} books")
    
    return hist_df, books_df, engine


def split_train_test(df):
    print(f"\n[3/6] Splitting train/test (ratio={TEST_RATIO})...")
    
    user_counts = df.groupby("user_id").size()
    valid_users = user_counts[user_counts >= MIN_RATINGS_PER_USER].index.tolist()
    df_valid = df[df["user_id"].isin(valid_users)].copy()
    
    print(f"    -> Users with >= {MIN_RATINGS_PER_USER} ratings: {len(valid_users):,}")
    
    if len(valid_users) > MAX_USERS_EVAL:
        np.random.seed(42)
        eval_users = np.random.choice(valid_users, MAX_USERS_EVAL, replace=False)
        df_valid = df_valid[df_valid["user_id"].isin(eval_users)]
        print(f"    -> Sampled {MAX_USERS_EVAL} users for evaluation")
    
    train_list = []
    test_list = []
    
    for uid, group in df_valid.groupby("user_id"):
        group = group.reset_index(drop=True)
        n = len(group)
        split_idx = int(n * (1 - TEST_RATIO))
        train_list.append(group.iloc[:split_idx])
        test_list.append(group.iloc[split_idx:])
    
    train_df = pd.concat(train_list, ignore_index=True)
    test_df = pd.concat(test_list, ignore_index=True)
    
    print(f"    -> Train: {len(train_df):,} interactions")
    print(f"    -> Test:  {len(test_df):,} interactions")
    
    return train_df, test_df


def collaborative_filtering_predict(train_df, target_user, k=20):
    """User-based CF - same logic as recommender.py"""
    pivot = train_df.pivot_table(index="user_id", columns="book_id", values="rating").fillna(0)
    
    if target_user not in pivot.index:
        return []
    
    user_sim = cosine_similarity(pivot)
    user_sim_df = pd.DataFrame(user_sim, index=pivot.index, columns=pivot.index)
    
    sim_scores = user_sim_df[target_user].sort_values(ascending=False)[1:TOP_SIMILAR_USERS + 1]
    
    target_ratings = pivot.loc[target_user]
    rated_books = set(int(bid) for bid in target_ratings[target_ratings > 0].index)
    
    rec_scores = {}
    for other_user, sim_score in sim_scores.items():
        if sim_score <= SIMILAR_THRESHOLD:
            continue
        other_ratings = pivot.loc[other_user]
        for book_id, rating in other_ratings.items():
            bid = int(book_id)
            if bid not in rated_books and rating > RATING_THRESHOLD:
                rec_scores[bid] = rec_scores.get(bid, 0) + sim_score * rating
    
    sorted_recs = sorted(rec_scores.items(), key=lambda x: x[1], reverse=True)[:k]
    return [bid for bid, _ in sorted_recs]


def item_based_predict(target_user, train_df, books_df, k=20):
    """Item-based fallback - same logic as recommender.py"""
    user_train = train_df[train_df["user_id"] == target_user]
    high_rated = user_train[user_train["rating"] >= 4]
    if high_rated.empty:
        high_rated = user_train
    
    rated_book_ids = set(user_train["book_id"].tolist())
    recs = []
    
    for _, row in high_rated.iterrows():
        bid = row["book_id"]
        book_row = books_df[books_df["book_id"] == bid]
        if book_row.empty:
            continue
        sim_str = book_row.iloc[0]["similar_books"]
        if pd.isna(sim_str):
            continue
        try:
            sim_ids = ast.literal_eval(sim_str)
            sim_ids = [int(s) for s in sim_ids if int(s) not in rated_book_ids]
            recs.extend(sim_ids)
        except:
            continue
    
    seen = set()
    unique_recs = []
    for r in recs:
        if r not in seen:
            seen.add(r)
            unique_recs.append(r)
    
    return unique_recs[:k]


# ======================== METRICS ========================

def precision_at_k(recommended, relevant, k):
    rec_k = recommended[:k]
    if not rec_k:
        return 0.0
    return len(set(rec_k) & set(relevant)) / k


def recall_at_k(recommended, relevant, k):
    rec_k = recommended[:k]
    if not relevant:
        return 0.0
    return len(set(rec_k) & set(relevant)) / len(relevant)


def hit_rate_at_k(recommended, relevant, k):
    rec_k = recommended[:k]
    return 1.0 if len(set(rec_k) & set(relevant)) > 0 else 0.0


def mrr_at_k(recommended, relevant, k):
    rec_k = recommended[:k]
    for i, item in enumerate(rec_k):
        if item in relevant:
            return 1.0 / (i + 1)
    return 0.0


def ndcg_at_k(recommended, relevant, k):
    rec_k = recommended[:k]
    dcg = 0.0
    for i, item in enumerate(rec_k):
        if item in relevant:
            dcg += 1.0 / np.log2(i + 2)
    
    ideal_hits = min(len(relevant), k)
    idcg = sum(1.0 / np.log2(i + 2) for i in range(ideal_hits))
    
    if idcg == 0:
        return 0.0
    return dcg / idcg


# ======================== MAIN ========================

def evaluate():
    hist_df, books_df, engine = load_data()
    train_df, test_df = split_train_test(hist_df)
    
    eval_users = test_df["user_id"].unique()
    max_k = max(K_VALUES)
    
    print(f"\n[4/6] Evaluating {len(eval_users)} users...")
    print(f"    -> K values: {K_VALUES}")
    print(f"    -> Method: User-based CF + Item-based Fallback")
    
    results = {k: {"precision": [], "recall": [], "hit": [], "mrr": [], "ndcg": []}
               for k in K_VALUES}
    
    cf_success = 0
    item_fallback = 0
    no_result = 0
    
    start_time = time.time()
    
    for idx, user in enumerate(eval_users):
        user_test = test_df[(test_df["user_id"] == user) & (test_df["rating"] > RATING_THRESHOLD)]
        relevant = user_test["book_id"].tolist()
        
        if not relevant:
            continue
        
        # CF prediction
        recommended = collaborative_filtering_predict(train_df, user, k=max_k)
        
        if recommended:
            cf_success += 1
        else:
            # Fallback to Item-based
            recommended = item_based_predict(user, train_df, books_df, k=max_k)
            if recommended:
                item_fallback += 1
            else:
                no_result += 1
                continue
        
        for k in K_VALUES:
            results[k]["precision"].append(precision_at_k(recommended, relevant, k))
            results[k]["recall"].append(recall_at_k(recommended, relevant, k))
            results[k]["hit"].append(hit_rate_at_k(recommended, relevant, k))
            results[k]["mrr"].append(mrr_at_k(recommended, relevant, k))
            results[k]["ndcg"].append(ndcg_at_k(recommended, relevant, k))
        
        if (idx + 1) % 25 == 0 or idx == len(eval_users) - 1:
            elapsed = time.time() - start_time
            print(f"    -> Processed {idx + 1}/{len(eval_users)} users ({elapsed:.1f}s)")
    
    elapsed_total = time.time() - start_time
    
    # ======================== PRINT RESULTS ========================
    print(f"\n[5/6] Strategy breakdown:")
    print(f"    -> CF success:         {cf_success}")
    print(f"    -> Item-based fallback: {item_fallback}")
    print(f"    -> No result:          {no_result}")
    
    n_evaluated = len(results[K_VALUES[0]]["precision"])
    
    print(f"\n[6/6] EVALUATION RESULTS ({n_evaluated} users evaluated)")
    print("=" * 60)
    
    header = f"{'Metric':<18}"
    for k in K_VALUES:
        header += f"{'@' + str(k):>10}"
    print(header)
    print("-" * 60)
    
    metric_names = [
        ("Precision", "precision"),
        ("Recall", "recall"),
        ("Hit Rate", "hit"),
        ("MRR", "mrr"),
        ("NDCG", "ndcg"),
    ]
    
    for display_name, key in metric_names:
        row = f"{display_name:<18}"
        for k in K_VALUES:
            vals = results[k][key]
            avg = np.mean(vals) if vals else 0.0
            row += f"{avg:>10.4f}"
        print(row)
    
    print("-" * 60)
    print(f"Total time: {elapsed_total:.1f}s")
    print("=" * 60)


if __name__ == "__main__":
    evaluate()
