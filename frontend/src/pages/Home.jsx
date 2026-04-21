import { useState, useEffect } from 'react';
import { useNavigate, Link, useLocation } from 'react-router-dom';
import { getColdStartRecs, getCollabRecs, getTrendingRecs } from '../api';

export default function Home() {
  const [loading, setLoading] = useState(true);
  
  // State cho Mode Grid (khi bấm chọn Category)
  const [gridBooks, setGridBooks] = useState([]);
  const [mode, setMode] = useState(''); 
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  
  // State cho Mode Multi-Carousel (Trang chủ mặc định)
  const [sections, setSections] = useState([]);
  
  const navigate = useNavigate();
  const location = useLocation();
  const queryParams = new URLSearchParams(location.search);
  const selectedGenre = queryParams.get('genre');

  useEffect(() => {
    const fetchRecommendations = async () => {
      setLoading(true);
      try {
        const savedGenres = localStorage.getItem('userGenres');
        const userId = localStorage.getItem('user_id');
        const parsedGenres = savedGenres ? JSON.parse(savedGenres) : [];

        if (!savedGenres && !selectedGenre) {
          navigate('/cold-start');
          return;
        }

        if (selectedGenre) {
           // USER SELECTED GENRE -> GRID MODE
           setMode(`Category: ${selectedGenre}`);
           const data = await getColdStartRecs([selectedGenre], page, 20);
           setGridBooks(data.books || []);
           setTotalPages(data.total_pages || 1);
        } else {
           // DISCOVERY MODE -> CAROUSEL MODE
           const newSections = [];
           
           // Luồng 1: Cá nhân hoá
           if (userId) {
             const collabData = await getCollabRecs(userId, 1, 15);
             if (collabData && collabData.books && collabData.books.length > 0) {
                 newSections.push({
                     title: "✨ Dành Riêng Cho Bạn",
                     books: collabData.books
                 });
             }
           }
           
           // Luồng 2: Trending
           const trendingData = await getTrendingRecs(15);
           if (trendingData && trendingData.books && trendingData.books.length > 0) {
               newSections.push({
                   title: "🔥 Đang Phổ Biến Nhất",
                   books: trendingData.books
               });
           }
           
           // Luồng 3: Cold Start / Mảng sở thích hiện tại
           if (parsedGenres.length > 0) {
               const coldData = await getColdStartRecs(parsedGenres, 1, 15);
               if (coldData && coldData.books && coldData.books.length > 0) {
                   newSections.push({
                       title: `🔮 Từ Thể Loại Yêu Thích Của Bạn`,
                       books: coldData.books
                   });
               }
           }
           
           setSections(newSections);
        }
      } catch (err) {
        console.error("Failed to load recommendations:", err);
      } finally {
        setLoading(false);
      }
    };

    fetchRecommendations();
  }, [navigate, location.search, page]);
  
  // Reset page to 1 when URL search changes
  useEffect(() => {
    setPage(1);
    setGridBooks([]);
    setSections([]);
  }, [location.search]);

  if (loading && gridBooks.length === 0 && sections.length === 0) {
    return <div className="loader-container"><div className="loader"></div></div>;
  }

  // RENDER BOOK CARD
  const renderBookCard = (book, className) => (
    <Link to={`/book/${book.book_id}`} key={book.book_id} className={`book-card glass-card ${className}`}>
        <img 
          src={book.image_url || 'https://via.placeholder.com/200x300?text=No+Cover'} 
          alt={book.title} 
          className="book-image"
          onError={(e) => { e.target.src = 'https://via.placeholder.com/200x300?text=No+Cover' }}
        />
        <div className="book-title" title={book.title}>{book.title}</div>
        <div className="book-author">{book.authors && book.authors.length > 0 ? (typeof book.authors === 'string' ? book.authors.replace(/[\[\]']/g, '') : book.authors.join(', ')) : 'Unknown Author'}</div>
        {book.average_rating > 0 && (
          <div className="rating-badge">
            ★ {parseFloat(book.average_rating).toFixed(2)}
          </div>
        )}
    </Link>
  );

  return (
    <div>
      {/* LOADING INDICATOR */}
      {loading && <div className="mb-4" style={{color: 'var(--text-secondary)'}}>Loading...</div>}

      {/* MODE 1: GRID MODE (CATEGORY IS SELECTED) */}
      {selectedGenre ? (
          <>
            <h2 className="mb-4 gradient-text">{mode} Recommendations</h2>
            {gridBooks.length === 0 && !loading ? (
              <p>No recommendations found at the moment.</p>
            ) : (
                <div className="grid book-grid">
                  {gridBooks.map(book => renderBookCard(book, ""))}
                </div>
            )}
            
            {/* Numbered Pagination Controls */}
            {totalPages >= 1 && (
                <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', gap: '8px', marginTop: '3rem', flexWrap: 'wrap' }}>
                <button 
                    className="btn btn-outline" 
                    style={{ padding: '8px 16px' }}
                    disabled={page <= 1} 
                    onClick={() => setPage(p => Math.max(1, p - 1))}
                >
                    Prev
                </button>
                
                {Array.from({ length: Math.min(5, totalPages) }, (_, i) => {
                    let startPage = Math.max(1, page - 2);
                    let endPage = Math.min(totalPages, startPage + 4);
                    if (endPage - startPage < 4) {
                        startPage = Math.max(1, endPage - 4);
                    }
                    const pageNum = startPage + i;
                    if (pageNum > totalPages) return null;
                    return (
                    <button
                        key={pageNum}
                        onClick={() => setPage(pageNum)}
                        className="btn"
                        style={{
                        padding: '8px 16px',
                        background: page === pageNum ? 'var(--gradient-accent)' : 'var(--bg-secondary)',
                        color: page === pageNum ? 'white' : 'var(--text-primary)',
                        border: page === pageNum ? 'none' : '1px solid var(--glass-border)'
                        }}
                    >
                        {pageNum}
                    </button>
                    );
                })}

                <button 
                    className="btn btn-outline" 
                    style={{ padding: '8px 16px' }}
                    disabled={page >= totalPages} 
                    onClick={() => setPage(p => Math.min(totalPages, p + 1))}
                >
                    Next
                </button>
                </div>
            )}
          </>
      ) : (
          /* MODE 2: CAROUSEL MODE (DISCOVERY) */
          <>
            <h1 className="mb-8 gradient-text" style={{fontSize: '2.5rem'}}>Khám phá thế giới sách</h1>
            
            {sections.length === 0 && !loading ? (
                <p>No recommendations found at the moment.</p>
            ) : (
                <div>
                   {sections.map((section, idx) => (
                       <div className="carousel-section" key={idx}>
                           <div className="carousel-title">{section.title}</div>
                           <div className="carousel-container">
                               {section.books.map(book => renderBookCard(book, "carousel-card"))}
                           </div>
                       </div>
                   ))}
                </div>
            )}
          </>
      )}
    </div>
  );
}
