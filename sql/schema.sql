-- Schema for data/output.db. Every statement is safe to run more than once.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS anime (
    anime_id    INTEGER PRIMARY KEY CHECK (anime_id > 0),
    title       TEXT    NOT NULL CHECK (length(trim(title)) > 0),
    score       REAL    CHECK (score IS NULL OR score BETWEEN 0 AND 10),
    year        INTEGER CHECK (year IS NULL OR year BETWEEN 1900 AND 2100),
    format      TEXT,
    members     INTEGER CHECK (members IS NULL OR members >= 0),
    source_url  TEXT,
    scraped_at  TEXT,
    loaded_at   TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS genre (
    genre_id    INTEGER PRIMARY KEY,
    name        TEXT    NOT NULL UNIQUE COLLATE NOCASE
);

CREATE TABLE IF NOT EXISTS anime_genre (
    anime_id    INTEGER NOT NULL REFERENCES anime (anime_id) ON DELETE CASCADE,
    genre_id    INTEGER NOT NULL REFERENCES genre (genre_id) ON DELETE CASCADE,
    PRIMARY KEY (anime_id, genre_id)
);

CREATE INDEX IF NOT EXISTS idx_anime_year ON anime (year);
CREATE INDEX IF NOT EXISTS idx_anime_score ON anime (score);
CREATE INDEX IF NOT EXISTS idx_anime_genre_genre ON anime_genre (genre_id);
