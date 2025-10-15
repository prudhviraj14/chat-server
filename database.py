import sqlite3
import time
import logging
from typing import List, Tuple, Optional

class DatabaseManager:
    def __init__(self, db_path: str = "chat_app.db"):
        self.db_path = db_path
        self.setup_logging()
        self.init_database()

    def setup_logging(self):
        logging.basicConfig(level=logging.INFO)
        self.logger = logging.getLogger(__name__)

    def get_connection(self):
        """Get thread-safe database connection"""
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def init_database(self):
        """Initialize all database tables"""
        tables = [
            # Users table
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                is_admin BOOLEAN DEFAULT FALSE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                is_online BOOLEAN DEFAULT FALSE
            )
            """,
            # Sessions table
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT UNIQUE NOT NULL,
                user_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                expires_at TIMESTAMP NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            )
            """,
            # Messages table
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender_id INTEGER NOT NULL,
                receiver_id INTEGER NOT NULL,
                content TEXT NOT NULL,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                is_delivered BOOLEAN DEFAULT FALSE,
                is_read BOOLEAN DEFAULT FALSE,
                FOREIGN KEY (sender_id) REFERENCES users (id) ON DELETE CASCADE,
                FOREIGN KEY (receiver_id) REFERENCES users (id) ON DELETE CASCADE
            )
            """,
            # User activity table
            """
            CREATE TABLE IF NOT EXISTS user_activity (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                activity_type TEXT NOT NULL,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            )
            """
        ]

        conn = self.get_connection()
        cursor = conn.cursor()
        
        for table_sql in tables:
            cursor.execute(table_sql)
        
        # Create default admin user
        cursor.execute('SELECT * FROM users WHERE username = ?', ('admin',))
        if not cursor.fetchone():
            import hashlib
            password_hash = hashlib.sha256('admin123'.encode()).hexdigest()
            cursor.execute(
                'INSERT INTO users (username, password_hash, is_admin) VALUES (?, ?, ?)',
                ('admin', password_hash, True)
            )
            self.logger.info("✅ Default admin user created: admin / admin123")
        
        conn.commit()
        conn.close()

    # User Management
    def add_user(self, username: str, password_hash: str, is_admin: bool = False) -> bool:
        """Add a new user to database"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute(
                'INSERT INTO users (username, password_hash, is_admin) VALUES (?, ?, ?)',
                (username, password_hash, is_admin)
            )
            conn.commit()
            conn.close()
            self.logger.info(f"✅ User registered: {username}")
            return True
        except sqlite3.IntegrityError:
            self.logger.warning(f"❌ Username already exists: {username}")
            return False

    def get_user_by_username(self, username: str) -> Optional[sqlite3.Row]:
        """Get user by username"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM users WHERE username = ?', (username,))
        user = cursor.fetchone()
        conn.close()
        return user

    def get_user_by_id(self, user_id: int) -> Optional[sqlite3.Row]:
        """Get user by ID"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM users WHERE id = ?', (user_id,))
        user = cursor.fetchone()
        conn.close()
        return user

    def update_user_activity(self, user_id: int):
        """Update user's last seen timestamp"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute(
            'UPDATE users SET last_seen = CURRENT_TIMESTAMP WHERE id = ?',
            (user_id,)
        )
        conn.commit()
        conn.close()

    def set_user_online_status(self, user_id: int, is_online: bool):
        """Set user online/offline status"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute(
            'UPDATE users SET is_online = ?, last_seen = CURRENT_TIMESTAMP WHERE id = ?',
            (is_online, user_id)
        )
        conn.commit()
        conn.close()

    def get_all_users(self) -> List[sqlite3.Row]:
        """Get all users with online status"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('''
            SELECT id, username, is_admin, created_at, last_seen, is_online,
                   (SELECT COUNT(*) FROM messages WHERE receiver_id = users.id AND is_read = FALSE) as unread_count
            FROM users 
            ORDER BY is_online DESC, username ASC
        ''')
        users = cursor.fetchall()
        conn.close()
        return users

    # Session Management
    def add_session(self, session_id: str, user_id: int, expires_at: float):
        """Add a new session"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute(
            'INSERT INTO sessions (session_id, user_id, expires_at) VALUES (?, ?, ?)',
            (session_id, user_id, expires_at)
        )
        conn.commit()
        conn.close()

    def get_session(self, session_id: str) -> Optional[sqlite3.Row]:
        """Get valid session"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('''
            SELECT s.*, u.username, u.is_admin 
            FROM sessions s 
            JOIN users u ON s.user_id = u.id 
            WHERE s.session_id = ? AND s.expires_at > datetime('now')
        ''', (session_id,))
        session = cursor.fetchone()
        conn.close()
        return session

    def delete_session(self, session_id: str):
        """Delete a session"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('DELETE FROM sessions WHERE session_id = ?', (session_id,))
        conn.commit()
        conn.close()

    def cleanup_sessions(self):
        """Clean up expired sessions"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('DELETE FROM sessions WHERE expires_at <= datetime("now")')
        conn.commit()
        conn.close()

    # Message Management
    def add_message(self, sender_id: int, receiver_id: int, content: str) -> bool:
        """Add a new message"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute(
                'INSERT INTO messages (sender_id, receiver_id, content) VALUES (?, ?, ?)',
                (sender_id, receiver_id, content)
            )
            conn.commit()
            conn.close()
            
            # Log activity
            self.log_activity(sender_id, 'sent_message')
            return True
        except Exception as e:
            self.logger.error(f"❌ Error adding message: {e}")
            return False

    def get_messages_between_users(self, user1_id: int, user2_id: int, limit: int = 100) -> List[sqlite3.Row]:
        """Get messages between two users"""
        conn = self.get_connection()
        cursor = conn.cursor()
        
        # Mark messages as delivered
        cursor.execute('''
            UPDATE messages 
            SET is_delivered = TRUE 
            WHERE receiver_id = ? AND sender_id = ? AND is_delivered = FALSE
        ''', (user1_id, user2_id))
        
        cursor.execute('''
            SELECT m.*, u.username as sender_username,
                   CASE 
                       WHEN m.is_read THEN 'read'
                       WHEN m.is_delivered THEN 'delivered' 
                       ELSE 'sent'
                   END as status
            FROM messages m
            JOIN users u ON m.sender_id = u.id
            WHERE (m.sender_id = ? AND m.receiver_id = ?) 
               OR (m.sender_id = ? AND m.receiver_id = ?)
            ORDER BY m.timestamp ASC
            LIMIT ?
        ''', (user1_id, user2_id, user2_id, user1_id, limit))
        
        messages = cursor.fetchall()
        conn.commit()
        conn.close()
        return messages

    def mark_messages_as_read(self, user_id: int, sender_id: int):
        """Mark messages as read"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE messages 
            SET is_read = TRUE 
            WHERE receiver_id = ? AND sender_id = ? AND is_read = FALSE
        ''', (user_id, sender_id))
        conn.commit()
        conn.close()

    def get_all_messages(self, limit: int = 1000) -> List[sqlite3.Row]:
        """Get all messages for admin"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('''
            SELECT m.*, s.username as sender_username, r.username as receiver_username
            FROM messages m
            JOIN users s ON m.sender_id = s.id
            JOIN users r ON m.receiver_id = r.id
            ORDER BY m.timestamp DESC
            LIMIT ?
        ''', (limit,))
        messages = cursor.fetchall()
        conn.close()
        return messages

    def get_unread_count(self, user_id: int, sender_id: int) -> int:
        """Get unread message count from specific user"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('''
            SELECT COUNT(*) as count 
            FROM messages 
            WHERE receiver_id = ? AND sender_id = ? AND is_read = FALSE
        ''', (user_id, sender_id))
        result = cursor.fetchone()
        conn.close()
        return result['count'] if result else 0

    # Activity Logging
    def log_activity(self, user_id: int, activity_type: str):
        """Log user activity"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute(
            'INSERT INTO user_activity (user_id, activity_type) VALUES (?, ?)',
            (user_id, activity_type)
        )
        conn.commit()
        conn.close()

    # Admin Statistics
    def get_system_stats(self):
        """Get system statistics for admin dashboard"""
        conn = self.get_connection()
        cursor = conn.cursor()
        
        stats = {}
        
        # Total users
        cursor.execute('SELECT COUNT(*) as count FROM users')
        stats['total_users'] = cursor.fetchone()['count']
        
        # Online users
        cursor.execute('SELECT COUNT(*) as count FROM users WHERE is_online = TRUE')
        stats['online_users'] = cursor.fetchone()['count']
        
        # Total messages
        cursor.execute('SELECT COUNT(*) as count FROM messages')
        stats['total_messages'] = cursor.fetchone()['count']
        
        # Messages today
        cursor.execute('SELECT COUNT(*) as count FROM messages WHERE date(timestamp) = date("now")')
        stats['messages_today'] = cursor.fetchone()['count']
        
        # Admin users
        cursor.execute('SELECT COUNT(*) as count FROM users WHERE is_admin = TRUE')
        stats['admin_users'] = cursor.fetchone()['count']
        
        conn.close()
        return stats