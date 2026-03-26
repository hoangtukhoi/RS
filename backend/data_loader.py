import pandas as pd
import ast
from functools import lru_cache

# Constants
PRODUCTS_PATH = "f:/rs_project/data/csv/clean_products.csv"
REVIEWS_PATH = "f:/rs_project/data/csv/reviews.csv"

@lru_cache(maxsize=1)
def load_products_data():
    """
    Load data from products, keeping only useful columns to save memory.
    """
    usecols = [
        "book_id", "title", "image_url", "authors", 
        "genres", "average_rating", "ratings_count", "similar_books"
    ]
    df = pd.read_csv(PRODUCTS_PATH, usecols=usecols)
    
    # Process specific fields if needed
    # Convert string representation of list to actual lists for genres
    df['genres'] = df['genres'].apply(lambda x: ast.literal_eval(x) if pd.notna(x) else [])
    df['similar_books'] = df['similar_books'].apply(lambda x: ast.literal_eval(x) if pd.notna(x) else [])
    
    # Fill NA for text fields
    df['title'] = df['title'].fillna("Unknown Title")
    df['image_url'] = df['image_url'].fillna("")
    
    return df

@lru_cache(maxsize=1)
def load_reviews_sample(n_rows=500000):
    """
    Load a sample of reviews for Collaborative Filtering to avoid OOM.
    """
    usecols = ["user_id", "book_id", "rating"]
    # We can load the first N rows or random N rows. 
    # For simplicity, load the first N rows.
    try:
        df = pd.read_csv(REVIEWS_PATH, usecols=usecols, nrows=n_rows)
        return df
    except Exception as e:
        print(f"Error loading reviews: {e}")
        return pd.DataFrame(columns=["user_id", "book_id", "rating"])

def get_all_genres():
    return [
        "Comic", "Dystopian", "Fantasy", "Horror", "Manga", 
        "Manhwa", "Romance", "Sci-Fi", "Young Adult", "Fiction",
        "Mystery", "Thriller", "Historical", "Nonfiction"
    ]
