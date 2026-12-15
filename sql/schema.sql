CREATE TABLE IF NOT EXISTS batches (
  id UUID PRIMARY KEY,
  chat_id BIGINT NOT NULL,
  message_id BIGINT,
  opens_at TIMESTAMPTZ NOT NULL,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','closed')),
  exclusive BOOLEAN NOT NULL DEFAULT FALSE,
  mode TEXT NOT NULL DEFAULT 'single' CHECK (mode IN ('single','multi')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS queues (
  id UUID PRIMARY KEY,
  batch_id UUID NOT NULL REFERENCES batches(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  sort_order INT NOT NULL,
  first_open BOOLEAN NOT NULL DEFAULT TRUE,
  first_deadline TIMESTAMPTZ NOT NULL,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','closed'))
);

CREATE TABLE IF NOT EXISTS participants (
  id BIGSERIAL PRIMARY KEY,
  queue_id UUID NOT NULL REFERENCES queues(id) ON DELETE CASCADE,
  user_id BIGINT NOT NULL,
  display_name TEXT NOT NULL,
  lane TEXT NOT NULL CHECK (lane IN ('first','main')),
  position INT NOT NULL DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE(queue_id, user_id)
);

CREATE INDEX IF NOT EXISTS participants_queue_idx ON participants(queue_id, lane, position);
CREATE INDEX IF NOT EXISTS queues_deadline_idx ON queues(first_deadline) WHERE first_open=TRUE;
CREATE INDEX IF NOT EXISTS batches_chat_created_idx ON batches(chat_id, created_at DESC);
