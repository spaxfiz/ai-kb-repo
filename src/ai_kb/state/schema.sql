CREATE TABLE IF NOT EXISTS source_files (
  source TEXT NOT NULL,
  path TEXT NOT NULL,
  fingerprint TEXT NOT NULL,
  last_seen REAL NOT NULL,
  PRIMARY KEY (source, path)
);

CREATE TABLE IF NOT EXISTS staging_files (
  source TEXT NOT NULL,
  path TEXT NOT NULL,
  fingerprint TEXT NOT NULL,
  staged_path TEXT NOT NULL,
  collected_at REAL NOT NULL,
  cleaned_at REAL,
  status TEXT NOT NULL DEFAULT 'collected',
  error TEXT,
  PRIMARY KEY (source, path)
);

CREATE TABLE IF NOT EXISTS conversations (
  conv_id TEXT PRIMARY KEY,
  source TEXT NOT NULL,
  host TEXT NOT NULL,
  content_hash TEXT,
  cleaned_path TEXT,
  redacted_path TEXT,
  archive_md_path TEXT,
  archive_json_path TEXT,
  archived_at REAL,
  duplicate_of TEXT,
  distilled INTEGER DEFAULT 0,
  filtered_keep INTEGER,
  filter_reason TEXT,
  created_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_conv_hash ON conversations(content_hash);
CREATE INDEX IF NOT EXISTS idx_conv_archive ON conversations(archived_at);
CREATE INDEX IF NOT EXISTS idx_conv_filter ON conversations(filtered_keep, distilled);

CREATE TABLE IF NOT EXISTS notes (
  slug TEXT PRIMARY KEY,
  path TEXT NOT NULL,
  project TEXT,
  content_type TEXT,
  confidence TEXT,
  word_count INTEGER,
  created TEXT
);

CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY,
  stage TEXT NOT NULL,
  host TEXT NOT NULL,
  started_at REAL NOT NULL,
  ended_at REAL,
  status TEXT NOT NULL,
  counts_json TEXT,
  error TEXT
);

CREATE TABLE IF NOT EXISTS v2_signal (
  conv_id TEXT PRIMARY KEY,
  keep INTEGER NOT NULL,
  reasons TEXT NOT NULL,
  decided_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS v2_msg_hashes (
  conv_id TEXT NOT NULL,
  msg_hash TEXT NOT NULL,
  PRIMARY KEY (conv_id, msg_hash)
);

CREATE INDEX IF NOT EXISTS idx_v2_msg_hash ON v2_msg_hashes(msg_hash);

CREATE TABLE IF NOT EXISTS v2_ingested (
  conv_id TEXT PRIMARY KEY,
  entry_count INTEGER NOT NULL DEFAULT 0,
  ingested_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS v2_triage (
  conv_id TEXT PRIMARY KEY,
  reason TEXT NOT NULL,
  created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS redaction_hits (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,
  placeholder TEXT NOT NULL,
  value_hash TEXT NOT NULL,
  location TEXT NOT NULL,
  created_at REAL NOT NULL
);
