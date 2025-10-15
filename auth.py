import hashlib
import secrets
import time
import logging
from database import DatabaseManager

class AuthManager:
    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager
        self.session_duration = 24 * 60 * 60  # 24 hours
        self.setup_logging()

    def setup_logging(self):
        self.logger = logging.getLogger(__name__)

    def hash_password(self, password: str) -> str:
        """Hash password using SHA256 with salt"""
        return hashlib.sha256(password.encode()).hexdigest()

    def verify_password(self, password: str, password_hash: str) -> bool:
        """Verify password against stored hash"""
        return self.hash_password(password) == password_hash

    def generate_session_id(self) -> str:
        """Generate secure random session ID"""
        return secrets.token_urlsafe(32)

    def register_user(self, username: str, password: str, is_admin: bool = False) -> tuple:
        """Register a new user"""
        if len(username) < 3:
            return False, "Username must be at least 3 characters"
        
        if len(password) < 6:
            return False, "Password must be at least 6 characters"
        
        # Check if username exists
        existing_user = self.db.get_user_by_username(username)
        if existing_user:
            return False, "Username already exists"
        
        # Hash password and create user
        password_hash = self.hash_password(password)
        success = self.db.add_user(username, password_hash, is_admin)
        
        if success:
            self.db.log_activity(
                self.db.get_user_by_username(username)['id'], 
                'registered'
            )
            return True, "User registered successfully"
        else:
            return False, "Registration failed"

    def login_user(self, username: str, password: str) -> tuple:
        """Authenticate user and create session"""
        user = self.db.get_user_by_username(username)
        if not user:
            return False, "User not found", None
        
        if not self.verify_password(password, user['password_hash']):
            return False, "Invalid password", None
        
        # Create session
        session_id = self.generate_session_id()
        expires_at = time.time() + self.session_duration
        
        self.db.add_session(session_id, user['id'], expires_at)
        self.db.set_user_online_status(user['id'], True)
        self.db.log_activity(user['id'], 'login')
        
        user_data = {
            'id': user['id'],
            'username': user['username'],
            'is_admin': bool(user['is_admin'])
        }
        
        self.logger.info(f"✅ User logged in: {username}")
        return True, user_data, session_id

    def logout_user(self, session_id: str):
        """Logout user by deleting session"""
        session = self.db.get_session(session_id)
        if session:
            self.db.set_user_online_status(session['user_id'], False)
            self.db.log_activity(session['user_id'], 'logout')
        self.db.delete_session(session_id)

    def get_user_from_session(self, session_id: str):
        """Get user from valid session"""
        if not session_id:
            return None
        
        session = self.db.get_session(session_id)
        if not session:
            return None
        
        # Update user activity
        self.db.update_user_activity(session['user_id'])
        return self.db.get_user_by_id(session['user_id'])

    def validate_session(self, session_id: str) -> bool:
        """Check if session is valid"""
        return self.get_user_from_session(session_id) is not None

    def cleanup_expired_sessions(self):
        """Clean up expired sessions and update online status"""
        self.db.cleanup_sessions()
        
        # Set users offline if they haven't been active for 5 minutes
        conn = self.db.get_connection()
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE users 
            SET is_online = FALSE 
            WHERE last_seen < datetime('now', '-5 minutes')
        ''')
        conn.commit()
        conn.close()