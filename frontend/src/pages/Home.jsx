import { useState, useEffect } from 'react';
import { useNavigate, Link, useLocation } from 'react-router-dom';
import { getColdStartRecs, getCollabRecs } from '../api';

export default function Home() {
  const [books, setBooks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [mode, setMode] = useState(''); 
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => {
    const fetchRecommendations = async () => {
      setLoading(true);
      try {
        const queryParams = new URLSearchParams(location.search);
        const selectedGenre = queryParams.get('genre');
        
        const savedGenres = localStorage.getItem('userGenres');
        const userId = localStorage.getItem('user_id');

        if (!savedGenres && !selectedGenre) {
          navigate('/cold-start');
          return;
        }

        const parsedGenres = savedGenres ? JSON.parse(savedGenres) : [];

        if (selectedGenre) {
           // User explicitly clicked a genre from Navbar
           setMode(`Category: ${selectedGenre}`);
           const data = await getColdStartRecs([selectedGenre], page, 20);
           setBooks(data.books || []);
           setTotalPages(data.total_pages || 1);
        } else if (userId) {
          // Logged in user, use CF
          setMode('Personalized');
          const data = await getCollabRecs(userId, page, 20);
          setBooks(data.books || []);
          setTotalPages(data.total_pages || 1);
        } else {
          // Cold Start based on local storage genres
          setMode('Based on your Genres');
          const data = await getColdStartRecs(parsedGenres, page, 20);
          setBooks(data.books || []);
          setTotalPages(data.total_pages || 1);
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
  }, [location.search]);

  if (loading && books.length === 0) {
    return <div className="loader-container"><div className="loader"></div></div>;
  }

  return (
    <div>
      <h2 className="mb-4 gradient-text">{mode} Recommendations</h2>
      
      {loading && <div className="mb-4" style={{color: 'var(--text-secondary)'}}>Loading...</div>}

      {books.length === 0 && !loading ? (
        <p>No recommendations found at the moment.</p>
      ) : (
        <>
          <div className="grid book-grid">
            {books.map(book => (
              <Link to={`/book/${book.book_id}`} key={book.book_id} className="book-card glass-card">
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
            ))}
          </div>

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
              
              {/* Generate Page Numbers */}
              {Array.from({ length: Math.min(5, totalPages) }, (_, i) => {
                // Logic to show a sliding window of 5 pages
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
      )}
    </div>
  );
}
