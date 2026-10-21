-- Migration 003: the finder's public verification question (Phase 10).
-- NOT YET APPLIED to any database (MySQL setup is still pending). Apply later with: python -m db.migrate
-- A found report may carry a short QUESTION that people who claim the item are asked, for example "What sticker is on the back?".
-- The question is public. The ANSWER stays in private_verification_detail, which is never shown publicly.
-- NOTE for the migration runner: do not put a semicolon inside a comment or string.

ALTER TABLE reports
  ADD COLUMN verification_question VARCHAR(200) NULL AFTER private_verification_detail;
