import { useState, useEffect } from 'react';
import { BrowserRouter as Router, Routes, Route, useNavigate, useLocation } from 'react-router-dom';
import ColdStart from './pages/ColdStart';
import Home from './pages/Home';
import BookDetail from './pages/BookDetail';
import Auth from './pages/Auth';
import { getGenres } from './api';
import './index.css';

function Navbar() {
  const navigate = useNavigate();
  const location = useLocation();
  const [genres, setGenres] = useState([]);
  const [showDropdown, setShowDropdown] = useState(false);
  
  const userId = localStorage.getItem('user_id');
  const username = localStorage.getItem('username');

  useEffect(() => {
    const fetchGenres = async () => {
      try {
        const data = await getGenres();
        setGenres(data);
      } catch (err) {
        console.error("Failed to load genres:", err);
      }
    };
    fetchGenres();
  }, []);

  const handleGenreClick = (genre) => {
    setShowDropdown(false);
    navigate(`/?genre=${encodeURIComponent(genre)}`);
  };

  return (
    <nav className="navbar" style={{ display: 'flex', flexDirection: 'column', gap: '1rem', alignItems: 'stretch' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', width: '100%' }}>
        <div 
          className="navbar-brand gradient-text" 
          style={{cursor: 'pointer'}} 
          onClick={() => navigate('/')}
        >
          BookExplorer
        </div>
        
        <div style={{ display: 'flex', gap: '10px' }}>
          {userId ? (
            <button className="btn btn-outline" style={{padding: '8px 16px', fontSize: '0.9rem'}} onClick={() => {
              localStorage.removeItem('user_id');
              localStorage.removeItem('username');
              localStorage.removeItem('userGenres');
              localStorage.removeItem('userRatings');
              window.location.href = '/login';
            }}>
              Logout ({username})
            </button>
          ) : (
            <button className="btn btn-primary" style={{padding: '8px 16px', fontSize: '0.9rem'}} onClick={() => navigate('/login')}>
              Login
            </button>
          )}
          
          <button className="btn btn-outline" style={{padding: '8px 16px', fontSize: '0.9rem'}} onClick={() => {
            if (!userId) localStorage.removeItem('userGenres');
            navigate('/cold-start');
          }}>
            {userId ? 'Update Preferences' : 'Reset Preferences'}
          </button>
        </div>
      </div>

      {/* Horizontal Genres List */}
      <div style={{
          display: 'flex', 
          overflowX: 'auto', 
          gap: '12px', 
          paddingBottom: '8px',
          scrollbarWidth: 'thin',
          scrollbarColor: 'var(--accent) transparent'
        }}>
        {genres.map(g => {
          const isSelected = location.search.includes(encodeURIComponent(g));
          return (
            <button
              key={g} 
              onClick={() => handleGenreClick(g)}
              className={`genre-pill ${isSelected ? 'selected' : ''}`}
              style={{ whiteSpace: 'nowrap', padding: '6px 16px', fontSize: '0.9rem' }}
            >
              {g}
            </button>
          )
        })}
      </div>
    </nav>
  );
}

function App() {
  return (
    <Router>
      <Navbar />
      <div className="container">
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/login" element={<Auth />} />
          <Route path="/cold-start" element={<ColdStart />} />
          <Route path="/book/:id" element={<BookDetail />} />
        </Routes>
      </div>
    </Router>
  );
}

export default App;
