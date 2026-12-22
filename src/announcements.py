"""Local user sessions and persistent broadcasts; no email or external services."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import secrets
import sqlite3
import time


class AccessError(Exception):
    pass


def digest(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


class AnnouncementStore:
    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin','agent')));
                CREATE TABLE IF NOT EXISTS invites (
                    token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS issues (
                    id INTEGER PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL, source_url TEXT,
                    author_id INTEGER NOT NULL REFERENCES users(id), published_at TEXT NOT NULL,
                    request_key TEXT NOT NULL, UNIQUE(author_id,request_key));
                CREATE TABLE IF NOT EXISTS issue_reads (
                    user_id INTEGER NOT NULL REFERENCES users(id), issue_id INTEGER NOT NULL REFERENCES issues(id),
                    read_at TEXT NOT NULL, PRIMARY KEY(user_id,issue_id));
            ''')

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            with db:
                yield db
        finally:
            db.close()

    def invite(self, name=None, role=None, user_id=None):
        if user_id is None and (not isinstance(name, str) or not 1 <= len(name.strip()) <= 100 or role not in ('admin', 'agent')):
            raise ValueError('Provide a name (1–100 characters) and admin or agent role')
        token = secrets.token_urlsafe(32)
        with self.connection() as db:
            if user_id is None:
                user = db.execute('INSERT INTO users(name,role) VALUES(?,?)', (name.strip(), role)).lastrowid
            else:
                if type(user_id) is not int or not db.execute('SELECT id FROM users WHERE id=?', (user_id,)).fetchone():
                    raise ValueError('User was not found; use the list command to see user IDs')
                user = user_id
                db.execute('DELETE FROM invites WHERE user_id=?', (user,))
            db.execute('INSERT INTO invites VALUES(?,?,?)', (digest(token), user, time.time() + 86400))
        return token

    def users(self):
        with self.connection() as db:
            return [dict(row) for row in db.execute('SELECT id,name,role FROM users ORDER BY id')]

    def redeem(self, token):
        if not isinstance(token, str) or not 20 <= len(token) <= 200:
            raise AccessError('Access link is invalid or expired')
        session = secrets.token_urlsafe(32)
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            invite = db.execute('SELECT user_id FROM invites WHERE token_hash=? AND expires>?', (digest(token), time.time())).fetchone()
            if not invite:
                raise AccessError('Access link is invalid, expired or already used')
            db.execute('DELETE FROM invites WHERE token_hash=?', (digest(token),))
            db.execute('INSERT INTO sessions VALUES(?,?,?)', (digest(session), invite['user_id'], time.time() + 43200))
        return session

    def user(self, session):
        if not session or len(session) > 200:
            return None
        with self.connection() as db:
            row = db.execute('SELECT u.id,u.name,u.role FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires>?',
                             (digest(session), time.time())).fetchone()
            return dict(row) if row else None

    def logout(self, session):
        if session:
            with self.connection() as db:
                db.execute('DELETE FROM sessions WHERE token_hash=?', (digest(session),))

    def publish(self, session, title, body, source_url, request_key):
        from src.directory import safe_url
        user = self.user(session)
        if not user or user['role'] != 'admin':
            raise AccessError('Only an administrator can publish issues')
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 160:
            raise ValueError('Enter an issue title (1–160 characters)')
        if not isinstance(body, str) or not 1 <= len(body.strip()) <= 10000:
            raise ValueError('Enter issue details (1–10,000 characters)')
        if source_url is not None and (not isinstance(source_url, str) or len(source_url) > 2048 or not safe_url(source_url)):
            raise ValueError('Source link must be a valid HTTPS URL or left empty')
        if not isinstance(request_key, str) or not 16 <= len(request_key) <= 100:
            raise ValueError('Publication request identifier is missing')
        title, body = title.strip(), body.strip()
        source_url = source_url.strip() if source_url else None
        now = datetime.now(timezone.utc).isoformat()
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            previous = db.execute('SELECT id,title,body,source_url FROM issues WHERE author_id=? AND request_key=?', (user['id'], request_key)).fetchone()
            if previous:
                if (previous['title'], previous['body'], previous['source_url']) != (title, body, source_url):
                    raise ValueError('Publication identifier was already used for different content')
                return previous['id']
            return db.execute('INSERT INTO issues(title,body,source_url,author_id,published_at,request_key) VALUES(?,?,?,?,?,?)',
                              (title, body, source_url, user['id'], now, request_key)).lastrowid

    def feed(self, session, before=None, query='', unread_only=False):
        user = self.user(session)
        if not user:
            raise AccessError('Sign in to view issues')
        if before is not None and (not isinstance(before, int) or before < 1):
            raise ValueError('Invalid page cursor')
        if not isinstance(query, str) or len(query) > 200:
            raise ValueError('Search must be at most 200 characters')
        with self.connection() as db:
            conditions = ['(? IS NULL OR i.id<?)']
            parameters = [user['id'], user['id'], user['id'], before, before]
            if unread_only:
                conditions.append('r.issue_id IS NULL AND i.author_id!=?')
                parameters.append(user['id'])
            for word in query.casefold().split():
                conditions.append('instr(lower(i.title || char(10) || i.body || char(10) || u.name),?)>0')
                parameters.append(word)
            rows = db.execute('''SELECT i.id,i.title,i.body,i.source_url AS sourceUrl,i.published_at AS publishedAt,
                u.name AS authorName, i.author_id=? AS isOwn, (r.issue_id IS NOT NULL OR i.author_id=?) AS isRead
                FROM issues i JOIN users u ON u.id=i.author_id
                LEFT JOIN issue_reads r ON r.issue_id=i.id AND r.user_id=?
                WHERE ''' + ' AND '.join(conditions) + ' ORDER BY i.id DESC LIMIT 51', parameters).fetchall()
            unread = db.execute('''SELECT COUNT(*) FROM issues i WHERE i.author_id!=? AND NOT EXISTS
                (SELECT 1 FROM issue_reads r WHERE r.issue_id=i.id AND r.user_id=?)''', (user['id'], user['id'])).fetchone()[0]
        items = [{**dict(row), 'isRead': bool(row['isRead']), 'isOwn': bool(row['isOwn'])} for row in rows[:50]]
        return {'items': items, 'unreadCount': unread, 'nextBefore': items[-1]['id'] if len(rows) > 50 else None}

    def mark_read(self, session, issue_id):
        user = self.user(session)
        if not user:
            raise AccessError('Sign in to mark an issue as read')
        if type(issue_id) is not int or issue_id < 1:
            raise ValueError('Invalid issue identifier')
        with self.connection() as db:
            if not db.execute('SELECT id FROM issues WHERE id=?', (issue_id,)).fetchone():
                raise ValueError('Issue was not found')
            db.execute('INSERT OR IGNORE INTO issue_reads VALUES(?,?,?)',
                       (user['id'], issue_id, datetime.now(timezone.utc).isoformat()))
