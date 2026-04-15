import axios from 'axios';

const API_URL = 'http://localhost:8000';

const api = axios.create({
  baseURL: API_URL,
});

export const getGenres = async () => {
  const response = await api.get('/genres');
  return response.data.genres;
};

export const getColdStartRecs = async (genres, page = 1, limit = 20) => {
  const response = await api.post('/recommend/cold-start', { genres, page, limit });
  return response.data.recommendations;
};

export const getTrendingRecs = async (limit = 20) => {
  const response = await api.post('/recommend/trending', { limit });
  return response.data.recommendations;
};

export const getItemRecs = async (bookId) => {
  const response = await api.get(`/recommend/item/${bookId}`);
  return response.data;
};

export const getCollabRecs = async (userId, page = 1, limit = 20) => {
  const response = await api.post('/recommend/collaborative', { user_id: userId, page, limit });
  return response.data.recommendations;
};

// Auth APIs
export const registerUser = async (username, email, password) => {
  const response = await api.post('/register', { username, email, password });
  return response.data;
};

export const loginUser = async (username, password) => {
  const response = await api.post('/login', { username, password });
  return response.data;
};

export const updatePreferences = async (userId, genres) => {
  const response = await api.post('/preferences', { user_id: userId, genres });
  return response.data;
};

export const submitRating = async (userId, bookId, rating) => {
  const response = await api.post('/ratings', { user_id: userId, book_id: bookId, rating });
  return response.data;
};

export const getUserRatings = async (userId) => {
  const response = await api.get(`/users/${userId}/ratings`);
  return response.data;
};

export default api;
