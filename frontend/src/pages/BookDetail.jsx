import { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import { getItemRecs, submitRating } from '../api';

export default function BookDetail() {
  const { id } = useParams();
  const [book, setBook] = useState(null);
  const [similarBooks, setSimilarBooks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [userRating, setUserRating] = useState(0);

  useEffect(() => {
    const fetchBookInfo = async () => {
      setLoading(true);
      try {
        const data = await getItemRecs(id);
        setBook(data.book);
        setSimilarBooks(data.recommendations);

        const savedRatings = localStorage.getItem('userRatings');
        if (savedRatings) {
          const parsedRatings = JSON.parse(savedRatings);
          const existing = parsedRatings.find(r => r.book_id === parseInt(id));
          if (existing) setUserRating(existing.rating);
          else setUserRating(0);
        } else {
            setUserRating(0);
        }

      } catch (err) {
        console.error("Failed to load book:", err);
      } finally {
        setLoading(false);
      }
    };
    fetchBookInfo();
  }, [id]);

  const handleRating = async (ratingScore) => {
    const userId = localStorage.getItem('user_id');
    if (!userId) {
      alert("Please login to rate this book and get personalized recommendations!");
      return;
    }
    
    try {
      await submitRating(userId, parseInt(id), ratingScore);
      setUserRating(ratingScore);
      
      const savedRatings = localStorage.getItem('userRatings') 
        ? JSON.parse(localStorage.getItem('userRatings')) 
        : [];
        
      const newRatings = savedRatings.filter(r => r.book_id !== parseInt(id));
      newRatings.push({ book_id: parseInt(id), rating: ratingScore });
      
      localStorage.setItem('userRatings', JSON.stringify(newRatings));
      
      // Re-fetch book to update UI with new ratings_count and average_rating
      const data = await getItemRecs(id);
      setBook(data.book);
      
    } catch (err) {
      console.error("Error saving rating:", err);
      alert("Failed to save rating.");
    }
  };

  if (loading) return <div className="loader-container"><div className="loader"></div></div>;
  if (!book) return <div className="container text-center"><h2 className="gradient-text">Book Not Found</h2></div>;

  const authorsDisplay = book.authors 
    ? (typeof book.authors === 'string' ? book.authors.replace(/[\[\]']/g, '') : book.authors.join(', ')) 
    : 'Unknown Author';

  return (
    <div>
      <div className="glass-card detail-layout mb-8">
        <div>
          <img 
            src={book.image_url || 'https://via.placeholder.com/300x450?text=No+Cover'} 
            alt={book.title} 
            className="book-image"
            style={{ width: '100%', borderRadius: '12px', boxShadow: '0 10px 30px rgba(0,0,0,0.5)', height: 'auto', aspectRatio: '2/3' }}
            onError={(e) => { e.target.src = 'https://via.placeholder.com/300x450?text=No+Cover' }}
          />
        </div>
        
        <div style={{ padding: '1rem 0' }}>
          <h1 className="mb-4 gradient-text" style={{ fontSize: '2.5rem' }}>{book.title}</h1>
          <h3 className="mb-4" style={{ color: 'var(--accent)', fontWeight: 500 }}>
            {authorsDisplay}
          </h3>
          
          <div className="rating-container" style={{ alignItems: 'center', background: 'var(--bg-secondary)', padding: '16px 24px', borderRadius: '12px', display: 'inline-flex' }}>
            <span style={{ fontSize: '1.2rem', fontWeight: 600, marginRight: '1rem' }}>
              Your Rating:
            </span>
            {[1, 2, 3, 4, 5].map(star => (
              <button
                key={star}
                className={`star-btn ${userRating >= star ? 'active' : ''}`}
                onClick={() => handleRating(star)}
                title={`Rate ${star} stars`}
              >
                ★
              </button>
            ))}
          </div>
          
          <p className="mt-8 mb-4">
            <strong>Average Rating:</strong> {book.average_rating > 0 ? `${parseFloat(book.average_rating).toFixed(2)} / 5.0` : 'N/A'}
            <span style={{ marginLeft: '10px', color: 'var(--text-secondary)' }}>
              ({book.ratings_count ? book.ratings_count.toLocaleString() : 0} ratings)
            </span>
          </p>
          
          <div className="mb-4" style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
            {Array.isArray(book.genres) ? book.genres.map((g, idx) => (
              <span key={idx} style={{ 
                background: 'var(--accent)', 
                color: 'white',
                padding: '6px 14px', 
                borderRadius: '16px', 
                fontSize: '0.85rem',
                fontWeight: 600
              }}>
                {g}
              </span>
            )) : null}
          </div>
          
          {book.description && (
            <div className="mt-6">
              <h4 className="gradient-text mb-2">Description</h4>
              <p style={{ lineHeight: '1.6', color: 'var(--text-secondary)', textAlign: 'justify' }}>
                {book.description}
              </p>
            </div>
          )}
        </div>
      </div>

      <h2 className="mb-8 gradient-text">Readers Also Enjoyed</h2>
      {similarBooks.length === 0 ? (
        <p>No similar books found.</p>
      ) : (
        <div className="grid book-grid">
          {similarBooks.map(simBook => {
            const simAuthors = simBook.authors ? (typeof simBook.authors === 'string' ? simBook.authors.replace(/[\[\]']/g, '') : simBook.authors.join(', ')) : 'Unknown Author';
            return (
              <Link to={`/book/${simBook.book_id}`} key={simBook.book_id} className="book-card glass-card">
                <img 
                  src={simBook.image_url || 'https://via.placeholder.com/200x300?text=No+Cover'} 
                  alt={simBook.title} 
                  className="book-image"
                  onError={(e) => { e.target.src = 'https://via.placeholder.com/200x300?text=No+Cover' }}
                />
                <div className="book-title" title={simBook.title}>{simBook.title}</div>
                <div className="book-author">{simAuthors}</div>
              </Link>
            );
          })}
        </div>
      )}
    </div>
  );
}
