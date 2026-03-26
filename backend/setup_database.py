import pandas as pd
from sqlalchemy import create_engine, text
import os

# 1. Cấu hình kết nối SQL (Dùng SQLite cho đơn giản, có thể thay bằng chuỗi kết nối MySQL/PostgreSQL)
# Ví dụ MySQL: engine = create_engine("mysql+pymysql://username:password@localhost/book_db")
DB_PATH = "f:/rs_project/data/book_explorer.db"
engine = create_engine(f"sqlite:///{DB_PATH}")

print("Vui lòng đợi! Đang tạo CSDL và upload dữ liệu lên SQL...")

# 2. Tạo bảng Users bằng SQL thuần
with engine.connect() as conn:
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            username VARCHAR(50) UNIQUE NOT NULL,
            email VARCHAR(100) UNIQUE NOT NULL,
            password_hash VARCHAR(255) NOT NULL,
            preferences TEXT, -- Lưu các Genre sở thích (Cold Start)
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """))
    print("✓ Đã tạo bảng 'users'")

# 3. Upload bảng Books (clean_products.csv)
products_path = "f:/rs_project/data/csv/clean_products.csv"
print(f"Đang upload data từ {products_path} (Sẽ mất vài phút tuỳ dung lượng)...")

# Chỉ giữ lại các cột cần thiết cho CSDL để tối ưu (để trong ngoặc)
usecols_books = [
    "book_id", "title", "image_url", "authors", 
    "genres", "average_rating", "ratings_count", "similar_books"
]
df_books = pd.read_csv(products_path, usecols=usecols_books)
# Sửa tên bảng lưu trên SQL là 'books'
df_books.to_sql("books", con=engine, if_exists="replace", index=False)
print("✓ Đã upload bảng 'books'")

# 4. Tạo bảng Đánh giá (Ratings/Reviews)
# Việc này mô phỏng bảng lưu kết quả khi User đánh giá sách trên Web
with engine.connect() as conn:
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS user_ratings (
            rating_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            book_id INTEGER NOT NULL,
            rating FLOAT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(user_id),
            FOREIGN KEY(book_id) REFERENCES books(book_id)
        )
    """))
    print("✓ Đã tạo bảng 'user_ratings'")

print(f"Hoàn thành! Database đã được lưu thành công tại: {DB_PATH}")
