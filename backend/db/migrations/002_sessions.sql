-- Migration 002: login sessions (decision D5: server-side sessions in an HTTP-only cookie).
-- NOT YET APPLIED to any database (MySQL setup is still pending). Apply later with: python -m db.migrate
-- The browser holds a random token. Only its SHA-256 hash is stored here, so a leaked database cannot be used to log in.
-- Unlike migration 001, this table uses ON DELETE CASCADE: removing a user should also remove their login sessions.
-- NOTE for the migration runner: do not put a semicolon inside a comment or string.

CREATE TABLE sessions (
  id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  token_hash CHAR(64)        NOT NULL,                       -- hex SHA-256 of the cookie token
  user_id    BIGINT UNSIGNED NOT NULL,
  created_at DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
  expires_at DATETIME        NOT NULL,                       -- stored in UTC
  PRIMARY KEY (id),
  UNIQUE KEY uq_sessions_token (token_hash),
  KEY ix_sessions_user (user_id),
  KEY ix_sessions_expires (expires_at),
  CONSTRAINT fk_sessions_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
