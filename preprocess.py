import pandas as pd
import ast
import re

# ===== 1. Đọc file =====
file_path = "F:/rs_project/data/csv/products.csv"   # <-- sửa path của bạn
df = pd.read_csv(file_path)

# ===== 2. Stopwords =====
STOPWORDS = [
    "to-read", "read", "currently-reading",
    "watchlist", "giveaway", "library",
    "calibre", "list", "friends",
    "owned", "default", "kindle", "ebook"
]

# ===== 3. Map genre =====
GENRE_MAP = {
    "fantasy": "Fantasy",
    "sf": "Sci-Fi",
    "science-fiction": "Sci-Fi",
    "sci-fi": "Sci-Fi",
    "dystopian": "Dystopian",
    "graphic-novels": "Comic",
    "comics": "Comic",
    "manga": "Manga",
    "manhwa": "Manhwa",
    "ya": "Young Adult",
    "young-adult": "Young Adult",
    "lgbt": "LGBTQ+",
    "lgbtq": "LGBTQ+",
    "romance": "Romance",
    "horror": "Horror",
}

# ===== 4. Hàm xử lý =====
def extract_genres(shelves_str):
    try:
        shelves = ast.literal_eval(shelves_str)
    except:
        return []

    # lấy top 10 theo count (giảm noise)
    shelves = sorted(
        shelves,
        key=lambda x: int(x.get("count", 0)),
        reverse=True
    )[:10]

    tags = [x.get("name", "").lower() for x in shelves]

    # clean
    tags = [
        t for t in tags
        if not any(sw in t for sw in STOPWORDS)
    ]

    # split + map
    genres = set()
    for t in tags:
        parts = re.split(r"[-_]", t)
        for p in parts:
            for key in GENRE_MAP:
                if key in p:
                    genres.add(GENRE_MAP[key])

    return list(genres)

# ===== 5. Apply =====
df["genres"] = df["popular_shelves"].astype(str).apply(extract_genres)

# ===== 6. Lưu lại =====
df.to_csv("F:/rs_project/data/csv/clean_products.csv", index=False)