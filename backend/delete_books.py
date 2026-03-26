from sqlalchemy import create_engine, text

engine = create_engine('sqlite:///f:/rs_project/data/book_explorer.db')

with engine.connect() as conn:
    # Xoa rating cua nhung truyen thuoc LGBTQ+
    conn.execute(text("DELETE FROM user_ratings WHERE book_id IN (SELECT book_id FROM books WHERE genres LIKE '%LGBTQ+%')"))
    # Xoa truyen
    res = conn.execute(text("DELETE FROM books WHERE genres LIKE '%LGBTQ+%'"))
    conn.commit()
    print(f"Deleted {res.rowcount} books from the database.")
