-- CampusConnect initial schema (migration 001).
-- Engine InnoDB (needed for foreign keys and transactions), character set utf8mb4 (full Unicode).
-- NOTE for the migration runner: it splits this file on the semicolon character, so never put one inside a comment or string.
--
-- Design notes (details in docs/DATABASE_SCHEMA.md):
--  * Nothing is deleted silently: every foreign key uses ON DELETE RESTRICT. Rows are closed or deactivated instead.
--  * Rules that need two tables at once (for example "you cannot claim your own report") are enforced in the API code.

CREATE TABLE users (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  email         VARCHAR(254)    NOT NULL,
  password_hash VARCHAR(255)    NOT NULL,                      -- hash only, never the password
  display_name  VARCHAR(100)    NOT NULL,
  contact_info  VARCHAR(255)    NULL,                          -- private: shown only after a claim is approved
  role          ENUM('student','admin') NOT NULL DEFAULT 'student',
  is_active     TINYINT(1)      NOT NULL DEFAULT 1,
  created_at    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_users_email (email),
  CONSTRAINT ck_users_email CHECK (CHAR_LENGTH(email) >= 3),
  CONSTRAINT ck_users_name CHECK (CHAR_LENGTH(TRIM(display_name)) >= 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE reports (
  id                          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id                     BIGINT UNSIGNED NOT NULL,          -- the person who made the report
  report_type                 ENUM('lost','found') NOT NULL,     -- one table for both kinds, told apart by this column
  title                       VARCHAR(100)    NOT NULL,
  category                    VARCHAR(50)     NOT NULL,          -- allowed values are validated by the API so the list can grow
  description                 TEXT            NOT NULL,          -- public text
  distinguishing_details      TEXT            NULL,              -- mainly for lost items
  private_verification_detail TEXT            NULL,              -- mainly for found items: NEVER shown publicly
  location                    VARCHAR(100)    NOT NULL,          -- approximate place
  event_date                  DATE            NOT NULL,          -- date lost or date found
  photo_path                  VARCHAR(255)    NULL,
  status                      ENUM('open','claim_pending','resolved','closed') NOT NULL DEFAULT 'open',
  resolved_at                 DATETIME        NULL,
  created_at                  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at                  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_reports_browse (report_type, status, event_date),
  KEY ix_reports_user (user_id),
  KEY ix_reports_category (category),
  KEY ix_reports_location (location),
  FULLTEXT KEY ft_reports_text (title, description),
  CONSTRAINT fk_reports_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE RESTRICT,
  CONSTRAINT ck_reports_title CHECK (CHAR_LENGTH(TRIM(title)) >= 3),
  CONSTRAINT ck_reports_resolved CHECK (status <> 'resolved' OR resolved_at IS NOT NULL)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE claims (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  report_id   BIGINT UNSIGNED NOT NULL,                          -- the found report being claimed
  claimant_id BIGINT UNSIGNED NOT NULL,                          -- who says it is theirs
  message     TEXT            NOT NULL,                          -- their answer to the verification question
  status      ENUM('pending','approved','rejected','withdrawn') NOT NULL DEFAULT 'pending',
  reviewed_by BIGINT UNSIGNED NULL,                              -- finder or admin who decided
  reviewed_at DATETIME        NULL,
  review_note VARCHAR(500)    NULL,
  created_at  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  -- Helper column: holds report_id only while the claim is approved, otherwise NULL.
  -- Its UNIQUE index below therefore allows at most ONE approved claim per report.
  approved_report_id BIGINT UNSIGNED GENERATED ALWAYS AS (IF(status = 'approved', report_id, NULL)) STORED,
  PRIMARY KEY (id),
  UNIQUE KEY uq_claims_one_per_user (report_id, claimant_id),
  UNIQUE KEY uq_claims_one_approved (approved_report_id),
  KEY ix_claims_claimant (claimant_id),
  KEY ix_claims_status (status),
  CONSTRAINT fk_claims_report FOREIGN KEY (report_id) REFERENCES reports (id) ON DELETE RESTRICT,
  CONSTRAINT fk_claims_claimant FOREIGN KEY (claimant_id) REFERENCES users (id) ON DELETE RESTRICT,
  CONSTRAINT fk_claims_reviewer FOREIGN KEY (reviewed_by) REFERENCES users (id) ON DELETE RESTRICT,
  CONSTRAINT ck_claims_reviewed CHECK (status IN ('pending','withdrawn') OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE help_requests (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id     BIGINT UNSIGNED NOT NULL,
  post_type   ENUM('request','offer') NOT NULL,                  -- "I need help" or "I can help"
  title       VARCHAR(100)    NOT NULL,
  description TEXT            NOT NULL,
  category    VARCHAR(50)     NOT NULL,
  location    VARCHAR(100)    NULL,
  status      ENUM('open','closed') NOT NULL DEFAULT 'open',
  created_at  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_help_browse (post_type, status, created_at),
  KEY ix_help_user (user_id),
  KEY ix_help_category (category),
  FULLTEXT KEY ft_help_text (title, description),
  CONSTRAINT fk_help_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE RESTRICT,
  CONSTRAINT ck_help_title CHECK (CHAR_LENGTH(TRIM(title)) >= 3)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE help_responses (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  help_id      BIGINT UNSIGNED NOT NULL,
  responder_id BIGINT UNSIGNED NOT NULL,
  message      TEXT            NOT NULL,
  is_accepted  TINYINT(1)      NOT NULL DEFAULT 0,
  created_at   DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_help_responses_once (help_id, responder_id),
  KEY ix_help_responses_responder (responder_id),
  CONSTRAINT fk_help_responses_help FOREIGN KEY (help_id) REFERENCES help_requests (id) ON DELETE RESTRICT,
  CONSTRAINT fk_help_responses_user FOREIGN KEY (responder_id) REFERENCES users (id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
