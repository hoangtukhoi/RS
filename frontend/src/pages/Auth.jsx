import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { loginUser, registerUser, getUserRatings } from '../api';

export default function Auth() {
  const [isLogin, setIsLogin] = useState(true);
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setLoading(true);

    try {
      if (isLogin) {
        const data = await loginUser(username, password);
        localStorage.setItem('user_id', data.user_id);
        localStorage.setItem('username', data.username);
        
        try {
          const ratingData = await getUserRatings(data.user_id);
          localStorage.setItem('userRatings', JSON.stringify(ratingData.ratings || []));
        } catch (e) {
          localStorage.setItem('userRatings', '[]');
        }
        
        if (data.preferences && data.preferences.length > 0) {
          localStorage.setItem('userGenres', JSON.stringify(data.preferences));
          navigate('/');
        } else {
          navigate('/cold-start');
        }
      } else {
        const data = await registerUser(username, email, password);
        localStorage.setItem('user_id', data.user_id);
        localStorage.setItem('username', data.username);
        localStorage.setItem('userRatings', '[]');
        // Navigate cold-start for new users
        navigate('/cold-start');
      }
    } catch (err) {
      setError(err.response?.data?.detail || "An error occurred");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={{ maxWidth: '400px', margin: '4rem auto', textAlign: 'center' }}>
      <div className="glass-card" style={{ padding: '2rem' }}>
        <h2 className="gradient-text mb-4">{isLogin ? 'Welcome Back' : 'Create Account'}</h2>
        
        {error && <div style={{ color: '#ff6b6b', marginBottom: '1rem', padding: '0.5rem', background: 'rgba(255, 107, 107, 0.1)', borderRadius: '6px' }}>{error}</div>}
        
        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          <div>
            <input 
              type="text" 
              placeholder="Username" 
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
              className="glass-card"
              style={{ width: '100%', padding: '10px 14px', border: '1px solid var(--glass-border)', background: 'rgba(255,255,255,0.05)', color: 'white', borderRadius: '8px' }}
            />
          </div>
          
          {!isLogin && (
            <div>
              <input 
                type="email" 
                placeholder="Email Address" 
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required={!isLogin}
                className="glass-card"
                style={{ width: '100%', padding: '10px 14px', border: '1px solid var(--glass-border)', background: 'rgba(255,255,255,0.05)', color: 'white', borderRadius: '8px' }}
              />
            </div>
          )}
          
          <div>
            <input 
              type="password" 
              placeholder="Password" 
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              className="glass-card"
              style={{ width: '100%', padding: '10px 14px', border: '1px solid var(--glass-border)', background: 'rgba(255,255,255,0.05)', color: 'white', borderRadius: '8px' }}
            />
          </div>
          
          <button 
            type="submit" 
            className="btn btn-primary" 
            disabled={loading}
            style={{ padding: '12px', marginTop: '10px', fontSize: '1rem' }}
          >
            {loading ? 'Processing...' : (isLogin ? 'Login to BookExplorer' : 'Sign Up')}
          </button>
        </form>
        
        <div style={{ marginTop: '1.5rem', color: 'var(--text-secondary)' }}>
          {isLogin ? "Don't have an account? " : "Already have an account? "}
          <span 
            onClick={() => { setIsLogin(!isLogin); setError(''); }} 
            className="gradient-text"
            style={{ cursor: 'pointer', fontWeight: 'bold' }}
          >
            {isLogin ? 'Register' : 'Login'}
          </span>
        </div>
      </div>
    </div>
  );
}
