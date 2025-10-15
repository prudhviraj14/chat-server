// Global Application State
class ChatApp {
    constructor() {
        this.currentUser = null;
        this.selectedUser = null;
        this.users = [];
        this.messages = new Map(); // user_id -> messages array
        this.pollingIntervals = new Map();
        this.isAuthenticated = false;
        
        this.initializeApp();
    }

    initializeApp() {
        this.setupEventListeners();
        this.checkAuthentication().then(authenticated => {
            if (authenticated) {
                this.initializeAuthenticatedApp();
            }
        });
    }

    // Authentication Methods
    async checkAuthentication() {
        try {
            const response = await this.apiCall('/api/check-auth');
            if (response.authenticated) {
                this.currentUser = response.user;
                this.isAuthenticated = true;
                this.updateUIForUser();
                return true;
            }
        } catch (error) {
            console.error('Auth check failed:', error);
        }
        return false;
    }

    async login(username, password) {
        try {
            const response = await this.apiCall('/api/login', 'POST', { username, password });
            
            if (response.success) {
                this.showMessage('Login successful!', 'success');
                this.currentUser = response.user;
                this.isAuthenticated = true;
                
                setTimeout(() => {
                    window.location.href = '/chat';
                }, 1000);
            } else {
                this.showMessage(response.error, 'error');
            }
        } catch (error) {
            this.showMessage('Login failed: ' + error.message, 'error');
        }
    }

    async register(username, password, isAdmin = false) {
        try {
            const response = await this.apiCall('/api/register', 'POST', { 
                username, 
                password, 
                is_admin: isAdmin 
            });
            
            if (response.success) {
                this.showMessage('Registration successful! Please login.', 'success');
                this.switchTab('login');
                document.getElementById('login-username').value = username;
            } else {
                this.showMessage(response.error, 'error');
            }
        } catch (error) {
            this.showMessage('Registration failed: ' + error.message, 'error');
        }
    }

    async logout() {
        try {
            await this.apiCall('/api/logout', 'POST');
            this.currentUser = null;
            this.isAuthenticated = false;
            this.stopAllPolling();
            window.location.href = '/';
        } catch (error) {
            console.error('Logout error:', error);
            window.location.href = '/';
        }
    }

    // UI Management
    updateUIForUser() {
        // Update user display in chat
        const currentUserElement = document.getElementById('current-username');
        const currentUserAvatar = document.getElementById('current-user-avatar');
        
        if (currentUserElement && this.currentUser) {
            currentUserElement.textContent = this.currentUser.username;
            currentUserAvatar.textContent = this.currentUser.username.charAt(0).toUpperCase();
        }

        // Show/hide admin button
        const adminBtn = document.getElementById('admin-btn');
        if (adminBtn) {
            adminBtn.style.display = this.currentUser?.is_admin ? 'block' : 'none';
        }
    }

    switchTab(tabName) {
        // Hide all tabs
        document.querySelectorAll('.tab-content').forEach(tab => {
            tab.classList.remove('active');
        });
        document.querySelectorAll('.tab-button').forEach(button => {
            button.classList.remove('active');
        });

        // Show selected tab
        const tabElement = document.getElementById(`${tabName}-tab`);
        const buttonElement = Array.from(document.querySelectorAll('.tab-button'))
            .find(btn => btn.textContent.toLowerCase().includes(tabName));
        
        if (tabElement) tabElement.classList.add('active');
        if (buttonElement) buttonElement.classList.add('active');
    }

    showMessage(message, type) {
        const messageElement = document.getElementById('auth-message');
        if (messageElement) {
            messageElement.textContent = message;
            messageElement.className = `message ${type}`;
            messageElement.classList.remove('hidden');
            
            setTimeout(() => {
                messageElement.classList.add('hidden');
            }, 5000);
        } else {
            alert(message);
        }
    }

    // User Management
    async loadUsers() {
        try {
            const response = await this.apiCall('/api/users');
            if (response.users) {
                this.users = response.users;
                this.displayUsers();
            }
        } catch (error) {
            console.error('Error loading users:', error);
        }
    }

    displayUsers() {
        const usersList = document.getElementById('users-list');
        if (!usersList) return;

        usersList.innerHTML = '';

        this.users.forEach(user => {
            if (user.id === this.currentUser.id) return;

            const userElement = this.createUserElement(user);
            usersList.appendChild(userElement);
        });
    }

    createUserElement(user) {
        const userElement = document.createElement('div');
        userElement.className = 'user-item';
        userElement.dataset.userId = user.id;
        
        const avatarText = user.username.charAt(0).toUpperCase();
        const lastSeen = this.formatLastSeen(user.last_seen);
        const isOnline = user.is_online;

        userElement.innerHTML = `
            <div class="user-avatar">${avatarText}</div>
            <div class="user-details">
                <div class="username">${this.escapeHtml(user.username)}</div>
                <div class="last-seen">${isOnline ? 'Online' : lastSeen}</div>
            </div>
            ${user.unread_count > 0 ? `<div class="unread-badge">${user.unread_count}</div>` : ''}
            ${isOnline ? '<div class="online-indicator"></div>' : ''}
        `;

        userElement.addEventListener('click', () => this.selectUser(user));
        return userElement;
    }

    selectUser(user) {
        this.selectedUser = user;
        
        // Update UI
        document.querySelectorAll('.user-item').forEach(item => {
            item.classList.remove('active');
        });
        document.querySelector(`[data-user-id="${user.id}"]`).classList.add('active');
        
        // Show chat interface
        this.showChatInterface();
        
        // Load messages
        this.loadMessages();
        
        // Mark messages as read
        this.markMessagesAsRead();
        
        // Start message polling for this chat
        this.startMessagePolling();
    }

    showChatInterface() {
        const welcomeScreen = document.getElementById('welcome-screen');
        const activeChat = document.getElementById('active-chat');
        const chatUsername = document.getElementById('chat-username');
        const chatUserAvatar = document.getElementById('chat-user-avatar');
        const chatUserStatus = document.getElementById('chat-user-status');

        if (welcomeScreen) welcomeScreen.classList.add('hidden');
        if (activeChat) activeChat.classList.remove('hidden');
        
        if (chatUsername) chatUsername.textContent = this.selectedUser.username;
        if (chatUserAvatar) chatUserAvatar.textContent = this.selectedUser.username.charAt(0).toUpperCase();
        if (chatUserStatus) {
            chatUserStatus.textContent = this.selectedUser.is_online ? 'Online' : this.formatLastSeen(this.selectedUser.last_seen);
            chatUserStatus.className = `user-status ${this.selectedUser.is_online ? 'online' : 'offline'}`;
        }
    }

    // Message Management
    async loadMessages() {
        if (!this.selectedUser) return;

        try {
            const response = await this.apiCall(`/api/messages?user_id=${this.selectedUser.id}`);
            if (response.messages) {
                this.messages.set(this.selectedUser.id, response.messages);
                this.displayMessages();
            }
        } catch (error) {
            console.error('Error loading messages:', error);
        }
    }

    displayMessages() {
        const container = document.getElementById('messages-container');
        if (!container || !this.selectedUser) return;

        const messages = this.messages.get(this.selectedUser.id) || [];
        container.innerHTML = '';

        messages.forEach(message => {
            const messageElement = this.createMessageElement(message);
            container.appendChild(messageElement);
        });

        // Scroll to bottom
        container.scrollTop = container.scrollHeight;
    }

    createMessageElement(message) {
        const messageElement = document.createElement('div');
        const isSent = message.sender_id === this.currentUser.id;
        
        messageElement.className = `message-bubble ${isSent ? 'sent' : 'received'}`;
        
        const time = this.formatTime(message.timestamp);
        const statusIcon = isSent ? this.getStatusIcon(message.status) : '';

        messageElement.innerHTML = `
            <div class="message-content">${this.escapeHtml(message.content)}</div>
            <div class="message-time">
                ${time}
                ${statusIcon}
            </div>
        `;

        return messageElement;
    }

    getStatusIcon(status) {
        const icons = {
            'sent': '✓',
            'delivered': '✓✓',
            'read': '✓✓ 👁️'
        };
        return `<span class="message-status status-${status}">${icons[status] || '✓'}</span>`;
    }

    async sendMessage() {
        const input = document.getElementById('message-input');
        const content = input?.value.trim();
        
        if (!content || !this.selectedUser) return;

        try {
            const response = await this.apiCall('/api/messages', 'POST', {
                receiver_id: this.selectedUser.id,
                content: content
            });

            if (response.success) {
                input.value = '';
                this.loadMessages(); // Reload to show the new message
            } else {
                this.showMessage('Failed to send message', 'error');
            }
        } catch (error) {
            this.showMessage('Error sending message: ' + error.message, 'error');
        }
    }

    async markMessagesAsRead() {
        if (!this.selectedUser) return;

        try {
            await this.apiCall('/api/mark-read', 'POST', {
                sender_id: this.selectedUser.id
            });
        } catch (error) {
            console.error('Error marking messages as read:', error);
        }
    }

    // Polling System
    startMessagePolling() {
        this.stopPolling('messages');
        
        const interval = setInterval(() => {
            if (this.selectedUser) {
                this.loadMessages();
            }
        }, 2000);
        
        this.pollingIntervals.set('messages', interval);
    }

    startUserPolling() {
        this.stopPolling('users');
        
        const interval = setInterval(() => {
            this.loadUsers();
        }, 5000);
        
        this.pollingIntervals.set('users', interval);
    }

    stopPolling(key) {
        if (this.pollingIntervals.has(key)) {
            clearInterval(this.pollingIntervals.get(key));
            this.pollingIntervals.delete(key);
        }
    }

    stopAllPolling() {
        this.pollingIntervals.forEach((interval, key) => {
            clearInterval(interval);
        });
        this.pollingIntervals.clear();
    }

    // Admin Functions
    async loadAdminData() {
        try {
            const response = await this.apiCall('/api/admin/data');
            if (response.users && response.messages && response.stats) {
                this.updateAdminDashboard(response);
            }
        } catch (error) {
            console.error('Error loading admin data:', error);
        }
    }

    updateAdminDashboard(data) {
        // Update stats
        document.getElementById('stat-total-users').textContent = data.stats.total_users;
        document.getElementById('stat-online-users').textContent = data.stats.online_users;
        document.getElementById('stat-total-messages').textContent = data.stats.total_messages;
        document.getElementById('stat-messages-today').textContent = data.stats.messages_today;

        // Update users table
        this.updateUsersTable(data.users);
        
        // Update messages table
        this.updateMessagesTable(data.messages);
        
        // Update timestamps
        this.updateLastUpdated();
    }

    updateUsersTable(users) {
        const table = document.getElementById('users-table');
        if (!table) return;

        table.innerHTML = users.map(user => `
            <tr>
                <td>${user.id}</td>
                <td>${this.escapeHtml(user.username)}</td>
                <td>
                    <span class="status-badge ${user.is_online ? 'status-online' : 'status-offline'}">
                        ${user.is_online ? 'Online' : 'Offline'}
                    </span>
                </td>
                <td>
                    <span class="role-badge ${user.is_admin ? 'role-admin' : 'role-user'}">
                        ${user.is_admin ? 'Admin' : 'User'}
                    </span>
                </td>
                <td>${this.formatTime(user.last_seen)}</td>
                <td>${this.formatTime(user.created_at)}</td>
            </tr>
        `).join('');
    }

    updateMessagesTable(messages) {
        const table = document.getElementById('messages-table');
        if (!table) return;

        table.innerHTML = messages.map(message => `
            <tr>
                <td>${message.id}</td>
                <td>${this.escapeHtml(message.sender_username)}</td>
                <td>${this.escapeHtml(message.receiver_username)}</td>
                <td>${this.escapeHtml(message.content)}</td>
                <td>
                    ${message.is_read ? 'Read' : message.is_delivered ? 'Delivered' : 'Sent'}
                </td>
                <td>${this.formatTime(message.timestamp)}</td>
            </tr>
        `).join('');
    }

    updateLastUpdated() {
        const now = new Date().toLocaleTimeString();
        document.querySelectorAll('.last-updated').forEach(element => {
            element.textContent = `Last updated: ${now}`;
        });
    }

    switchAdminTab(tabName) {
        // Hide all tabs
        document.querySelectorAll('.tab-content').forEach(tab => {
            tab.classList.remove('active');
        });
        document.querySelectorAll('.admin-tab').forEach(button => {
            button.classList.remove('active');
        });

        // Show selected tab
        const tabElement = document.getElementById(`${tabName}-tab`);
        const buttonElement = document.querySelector(`[data-tab="${tabName}"]`);
        
        if (tabElement) tabElement.classList.add('active');
        if (buttonElement) buttonElement.classList.add('active');
    }

    // Utility Methods
    async apiCall(endpoint, method = 'GET', data = null) {
        const options = {
            method: method,
            headers: {
                'Content-Type': 'application/json',
            },
            credentials: 'include'
        };

        if (data && method !== 'GET') {
            options.body = JSON.stringify(data);
        }

        const response = await fetch(endpoint, options);
        
        if (!response.ok) {
            throw new Error(`HTTP error! status: ${response.status}`);
        }
        
        return await response.json();
    }

    escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }

    formatTime(timestamp) {
        const date = new Date(timestamp);
        const now = new Date();
        const diff = now - date;
        
        // If today, show time
        if (date.toDateString() === now.toDateString()) {
            return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        }
        
        // If this week, show day name
        if (diff < 7 * 24 * 60 * 60 * 1000) {
            return date.toLocaleDateString([], { weekday: 'short' });
        }
        
        // Otherwise show date
        return date.toLocaleDateString();
    }

    formatLastSeen(timestamp) {
        const date = new Date(timestamp);
        const now = new Date();
        const diff = now - date;
        
        if (diff < 60 * 1000) return 'Just now';
        if (diff < 60 * 60 * 1000) return `${Math.floor(diff / (60 * 1000))}m ago`;
        if (diff < 24 * 60 * 60 * 1000) return `${Math.floor(diff / (60 * 60 * 1000))}h ago`;
        
        return date.toLocaleDateString();
    }

    // Event Listeners
    setupEventListeners() {
        // Auth page events
        const loginForm = document.getElementById('login-form');
        const registerForm = document.getElementById('register-form');
        
        if (loginForm) {
            loginForm.addEventListener('submit', (e) => {
                e.preventDefault();
                const username = document.getElementById('login-username').value;
                const password = document.getElementById('login-password').value;
                this.login(username, password);
            });
        }
        
        if (registerForm) {
            registerForm.addEventListener('submit', (e) => {
                e.preventDefault();
                const username = document.getElementById('register-username').value;
                const password = document.getElementById('register-password').value;
                const isAdmin = document.getElementById('register-admin').checked;
                this.register(username, password, isAdmin);
            });
        }

        // Chat page events
        const logoutBtn = document.getElementById('logout-btn');
        const adminBtn = document.getElementById('admin-btn');
        const sendBtn = document.getElementById('send-btn');
        const messageInput = document.getElementById('message-input');
        const backToChatBtn = document.getElementById('back-to-chat');
        const adminLogoutBtn = document.getElementById('admin-logout');

        if (logoutBtn) logoutBtn.addEventListener('click', () => this.logout());
        if (adminBtn) adminBtn.addEventListener('click', () => window.location.href = '/admin');
        if (sendBtn) sendBtn.addEventListener('click', () => this.sendMessage());
        if (messageInput) {
            messageInput.addEventListener('keypress', (e) => {
                if (e.key === 'Enter') {
                    this.sendMessage();
                }
            });
        }
        if (backToChatBtn) backToChatBtn.addEventListener('click', () => window.location.href = '/chat');
        if (adminLogoutBtn) adminLogoutBtn.addEventListener('click', () => this.logout());

        // Admin tab events
        document.querySelectorAll('.admin-tab').forEach(tab => {
            tab.addEventListener('click', (e) => {
                this.switchAdminTab(e.target.dataset.tab);
            });
        });
    }

    // Initialization for authenticated apps
    initializeAuthenticatedApp() {
        if (window.location.pathname === '/chat') {
            this.initializeChatPage();
        } else if (window.location.pathname === '/admin') {
            this.initializeAdminPage();
        }
    }

    initializeChatPage() {
        this.loadUsers();
        this.startUserPolling();
        
        // Setup search functionality
        const searchInput = document.getElementById('user-search');
        if (searchInput) {
            searchInput.addEventListener('input', (e) => {
                this.filterUsers(e.target.value);
            });
        }
    }

    initializeAdminPage() {
        this.loadAdminData();
        // Refresh admin data every 10 seconds
        setInterval(() => this.loadAdminData(), 10000);
    }

    filterUsers(searchTerm) {
        const usersList = document.getElementById('users-list');
        if (!usersList) return;

        const userItems = usersList.querySelectorAll('.user-item');
        userItems.forEach(item => {
            const username = item.querySelector('.username').textContent.toLowerCase();
            const matches = username.includes(searchTerm.toLowerCase());
            item.style.display = matches ? 'flex' : 'none';
        });
    }
}

// Initialize the application when DOM is loaded
document.addEventListener('DOMContentLoaded', function() {
    window.chatApp = new ChatApp();
});

// Cleanup on page unload
window.addEventListener('beforeunload', function() {
    if (window.chatApp) {
        window.chatApp.stopAllPolling();
    }
});