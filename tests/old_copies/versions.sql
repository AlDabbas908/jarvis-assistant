CREATE TABLE items (id TEXT PRIMARY KEY, path TEXT NOT NULL, identity TEXT UNIQUE, reason TEXT, mode INTEGER, stamp TEXT);
CREATE INDEX locations ON items(path);
CREATE TABLE earlier (item TEXT REFERENCES items ON DELETE CASCADE, path TEXT, PRIMARY KEY(item, path));
CREATE TABLE copies (id INTEGER PRIMARY KEY AUTOINCREMENT, item TEXT REFERENCES items ON DELETE CASCADE,
                     at REAL, hash TEXT, size INTEGER);
CREATE INDEX history ON copies(item, id);
CREATE INDEX content ON copies(hash);
CREATE TABLE pending (hash TEXT PRIMARY KEY);
CREATE TRIGGER releasing AFTER DELETE ON copies BEGIN
    INSERT OR IGNORE INTO pending VALUES (OLD.hash);
END;
CREATE TABLE restores (ticket TEXT PRIMARY KEY, item TEXT REFERENCES items ON DELETE CASCADE, at TEXT,
                       before INTEGER REFERENCES copies ON DELETE CASCADE, chosen INTEGER REFERENCES copies ON DELETE CASCADE,
                       path TEXT, parent TEXT, placed TEXT, original INTEGER, complete INTEGER);
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT);
PRAGMA user_version=1;
