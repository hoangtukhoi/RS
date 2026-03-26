import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { getGenres, updatePreferences } from '../api';

export default function ColdStart() {
  const [genres, setGenres] = useState([]);
  const [selected, setSelected] = useState(new Set());
  const [loading, setLoading] = useState(true);
  const navigate = useNavigate();

  useEffect(() => {
    // Nếu user đã có sở thích, bỏ qua trang này
    if (localStorage.getItem('userGenres')) {
      navigate('/');
      return;
    }

    const fetchGenres = async () => {
      try {
        const data = await getGenres();
        setGenres(data);
      } catch (err) {
        console.error("Failed to load genres:", err);
      } finally {
        setLoading(false);
      }
    };
    fetchGenres();
  }, [navigate]);

  const toggleGenre = (genre) => {
    const newSelected = new Set(selected);
    if (newSelected.has(genre)) {
      newSelected.delete(genre);
    } else {
      newSelected.add(genre);
    }
    setSelected(newSelected);
  };

  const handleFinish = async () => {
    if (selected.size === 0) return;
    try {
      setLoading(true);
      const userId = localStorage.getItem('user_id');
      const selectedGenresArray = Array.from(selected);
      if (userId) {
        await updatePreferences(userId, selectedGenresArray);
      }
      localStorage.setItem('userGenres', JSON.stringify(selectedGenresArray));
      navigate('/');
    } catch (err) {
      console.error("Failed to save preferences:", err);
      alert("Failed to save preferences. Please try again.");
    } finally {
      setLoading(false);
    }
  };

  if (loading) {
    return <div className="loader-container"><div className="loader"></div></div>;
  }

  return (
    <div className="glass-card" style={{ maxWidth: '800px', margin: '0 auto', textAlign: 'center' }}>
      <h1 className="mb-4 gradient-text" style={{ fontSize: '2.5rem' }}>Personalize Your Experience</h1>
      <p className="mb-8" style={{ fontSize: '1.2rem' }}>
        Select a few genres you enjoy, and we'll curate a list of books just for you.
      </p>
      
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '12px', justifyContent: 'center', marginBottom: '3rem' }}>
        {genres.map(genre => (
          <button
            key={genre}
            onClick={() => toggleGenre(genre)}
            className={`genre-pill ${selected.has(genre) ? 'selected' : ''}`}
          >
            {genre}
          </button>
        ))}
      </div>

      <button 
        className="btn btn-primary" 
        onClick={handleFinish}
        disabled={selected.size === 0}
        style={{ fontSize: '1.2rem', padding: '16px 48px' }}
      >
        Continue to My Books
      </button>
    </div>
  );
}
