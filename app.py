import http.server
import socketserver
import json
import time
import os
import logging
from urllib.parse import urlparse, parse_qs
from database import DatabaseManager
from auth import AuthManager

class ChatRequestHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        self.db = DatabaseManager()
        self.auth = AuthManager(self.db)
        self.setup_logging()
        super().__init__(*args, **kwargs)
    
    def setup_logging(self):
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s'
        )
        self.logger = logging.getLogger(__name__)
    
    def do_GET(self):
        """Handle GET requests"""
        try:
            self.auth.cleanup_expired_sessions()
            
            parsed_path = urlparse(self.path)
            path = parsed_path.path
            
            # Serve static files
            if path.startswith('/static/'):
                return super().do_GET()
            
            # API endpoints
            if path == '/api/users':
                self.serve_users()
            elif path == '/api/messages':
                self.serve_messages()
            elif path == '/api/admin/data':
                self.serve_admin_data()
            elif path == '/api/check-auth':
                self.check_auth()
            elif path == '/api/unread-counts':
                self.serve_unread_counts()
            else:
                # Serve HTML pages
                self.serve_html_pages(path)
                
        except Exception as e:
            self.logger.error(f"GET error: {e}")
            self.send_error(500, f"Server error: {str(e)}")
    
    def do_POST(self):
        """Handle POST requests"""
        try:
            content_length = int(self.headers.get('Content-Length', 0))
            if content_length > 0:
                post_data = self.rfile.read(content_length)
                data = json.loads(post_data.decode('utf-8'))
            else:
                data = {}
            
            parsed_path = urlparse(self.path)
            path = parsed_path.path
            
            if path == '/api/register':
                self.handle_register(data)
            elif path == '/api/login':
                self.handle_login(data)
            elif path == '/api/logout':
                self.handle_logout()
            elif path == '/api/messages':
                self.handle_send_message(data)
            elif path == '/api/mark-read':
                self.handle_mark_read(data)
            else:
                self.send_error(404, "Endpoint not found")
                
        except Exception as e:
            self.logger.error(f"POST error: {e}")
            self.send_error(500, f"Server error: {str(e)}")
    
    def serve_html_pages(self, path):
        """Serve HTML pages"""
        pages = {
            '/': 'templates/index.html',
            '/chat': 'templates/chat.html',
            '/admin': 'templates/admin.html'
        }
        
        if path in pages:
            self.serve_file(pages[path], 'text/html')
        else:
            self.send_error(404, "Page not found")
    
    def serve_file(self, filename, content_type):
        """Serve static files with security headers"""
        try:
            with open(filename, 'rb') as file:
                content = file.read()
            
            self.send_response(200)
            self.send_header('Content-type', content_type)
            self.send_header('Content-Length', str(len(content)))
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('X-Frame-Options', 'DENY')
            self.end_headers()
            self.wfile.write(content)
        except FileNotFoundError:
            self.send_error(404, "File not found")
    
    def serve_json(self, data, status=200):
        """Serve JSON response with security headers"""
        json_data = json.dumps(data)
        self.send_response(status)
        self.send_header('Content-type', 'application/json')
        self.send_header('Content-Length', str(len(json_data)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(json_data.encode())
    
    def get_session_id(self):
        """Extract session ID from cookies securely"""
        cookie_header = self.headers.get('Cookie', '')
        for cookie in cookie_header.split(';'):
            cookie = cookie.strip()
            if cookie.startswith('session_id='):
                return cookie.split('=', 1)[1]
        return None
    
    # Authentication Handlers
    def handle_register(self, data):
        """Handle user registration"""
        username = data.get('username', '').strip()
        password = data.get('password', '')
        is_admin = data.get('is_admin', False)
        
        success, message = self.auth.register_user(username, password, is_admin)
        self.serve_json({'success': success, 'message': message})
    
    def handle_login(self, data):
        """Handle user login"""
        username = data.get('username', '').strip()
        password = data.get('password', '')
        
        success, user_data, session_id = self.auth.login_user(username, password)
        
        if success:
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.send_header('Set-Cookie', 
                f'session_id={session_id}; HttpOnly; Secure; SameSite=Strict; Path=/')
            self.end_headers()
            self.wfile.write(json.dumps({
                'success': True, 
                'user': user_data
            }).encode())
        else:
            self.serve_json({'success': False, 'error': user_data})
    
    def handle_logout(self):
        """Handle user logout"""
        session_id = self.get_session_id()
        if session_id:
            self.auth.logout_user(session_id)
        
        self.send_response(200)
        self.send_header('Content-type', 'application/json')
        self.send_header('Set-Cookie', 
            'session_id=; HttpOnly; Secure; SameSite=Strict; Path=/; Max-Age=0')
        self.end_headers()
        self.wfile.write(json.dumps({'success': True}).encode())
    
    def check_auth(self):
        """Check authentication status"""
        session_id = self.get_session_id()
        user = self.auth.get_user_from_session(session_id)
        
        if user:
            user_data = {
                'id': user['id'],
                'username': user['username'],
                'is_admin': bool(user['is_admin'])
            }
            self.serve_json({'authenticated': True, 'user': user_data})
        else:
            self.serve_json({'authenticated': False})
    
    # User Management
    def serve_users(self):
        """Serve list of users with online status"""
        session_id = self.get_session_id()
        current_user = self.auth.get_user_from_session(session_id)
        
        if not current_user:
            self.send_error(401, "Not authenticated")
            return
        
        users = self.db.get_all_users()
        safe_users = []
        
        for user in users:
            safe_users.append({
                'id': user['id'],
                'username': user['username'],
                'is_admin': bool(user['is_admin']),
                'is_online': bool(user['is_online']),
                'last_seen': user['last_seen'],
                'unread_count': user['unread_count'] or 0
            })
        
        self.serve_json({'users': safe_users})
    
    def serve_unread_counts(self):
        """Serve unread message counts for current user"""
        session_id = self.get_session_id()
        current_user = self.auth.get_user_from_session(session_id)
        
        if not current_user:
            self.send_error(401, "Not authenticated")
            return
        
        users = self.db.get_all_users()
        unread_counts = {}
        
        for user in users:
            if user['id'] != current_user['id']:
                count = self.db.get_unread_count(current_user['id'], user['id'])
                unread_counts[user['id']] = count
        
        self.serve_json({'unread_counts': unread_counts})
    
    # Message Management
    def serve_messages(self):
        """Serve messages for a conversation"""
        session_id = self.get_session_id()
        current_user = self.auth.get_user_from_session(session_id)
        
        if not current_user:
            self.send_error(401, "Not authenticated")
            return
        
        parsed_path = urlparse(self.path)
        query_params = parse_qs(parsed_path.query)
        other_user_id = query_params.get('user_id', [None])[0]
        
        if not other_user_id:
            self.send_error(400, "User ID required")
            return
        
        # Mark messages as read when fetching
        self.db.mark_messages_as_read(current_user['id'], int(other_user_id))
        
        messages = self.db.get_messages_between_users(
            current_user['id'], 
            int(other_user_id)
        )
        
        formatted_messages = []
        for msg in messages:
            formatted_messages.append({
                'id': msg['id'],
                'sender_id': msg['sender_id'],
                'receiver_id': msg['receiver_id'],
                'content': msg['content'],
                'timestamp': msg['timestamp'],
                'sender_username': msg['sender_username'],
                'status': msg['status']
            })
        
        self.serve_json({'messages': formatted_messages})
    
    def handle_send_message(self, data):
        """Handle sending a message"""
        session_id = self.get_session_id()
        current_user = self.auth.get_user_from_session(session_id)
        
        if not current_user:
            self.send_error(401, "Not authenticated")
            return
        
        receiver_id = data.get('receiver_id')
        content = data.get('content', '').strip()
        
        if not content:
            self.serve_json({'success': False, 'error': 'Message content required'})
            return
        
        if len(content) > 1000:
            self.serve_json({'success': False, 'error': 'Message too long'})
            return
        
        success = self.db.add_message(current_user['id'], receiver_id, content)
        self.serve_json({'success': success})
    
    def handle_mark_read(self, data):
        """Mark messages as read"""
        session_id = self.get_session_id()
        current_user = self.auth.get_user_from_session(session_id)
        
        if not current_user:
            self.send_error(401, "Not authenticated")
            return
        
        sender_id = data.get('sender_id')
        if sender_id:
            self.db.mark_messages_as_read(current_user['id'], sender_id)
        
        self.serve_json({'success': True})
    
    # Admin Features
    def serve_admin_data(self):
        """Serve admin dashboard data"""
        session_id = self.get_session_id()
        user = self.auth.get_user_from_session(session_id)
        
        if not user or not user['is_admin']:
            self.send_error(403, "Admin access required")
            return
        
        # Get all users
        users = self.db.get_all_users()
        safe_users = []
        for user_data in users:
            safe_users.append({
                'id': user_data['id'],
                'username': user_data['username'],
                'is_admin': bool(user_data['is_admin']),
                'is_online': bool(user_data['is_online']),
                'last_seen': user_data['last_seen'],
                'created_at': user_data['created_at']
            })
        
        # Get all messages
        all_messages = self.db.get_all_messages(100)
        formatted_messages = []
        for msg in all_messages:
            formatted_messages.append({
                'id': msg['id'],
                'sender_id': msg['sender_id'],
                'receiver_id': msg['receiver_id'],
                'content': msg['content'],
                'timestamp': msg['timestamp'],
                'sender_username': msg['sender_username'],
                'receiver_username': msg['receiver_username'],
                'is_delivered': bool(msg['is_delivered']),
                'is_read': bool(msg['is_read'])
            })
        
        # Get system stats
        stats = self.db.get_system_stats()
        stats['server_time'] = time.time()
        
        self.serve_json({
            'users': safe_users,
            'messages': formatted_messages,
            'stats': stats
        })

def run_server():
    """Start the HTTP server"""
    PORT = int(os.environ.get('PORT', 8000))
    HOST = os.environ.get('HOST', '')
    
    with socketserver.TCPServer((HOST, PORT), ChatRequestHandler) as httpd:
        print(f"🚀 WhatsApp-like Chat Server running on port {PORT}")
        print(f"📧 Access at: http://localhost:{PORT}")
        print(f"🔧 Admin dashboard: http://localhost:{PORT}/admin")
        print("👤 Default admin: admin / admin123")
        print("⏰ User online status updates every 5 minutes")
        httpd.serve_forever()

if __name__ == "__main__":
    run_server()