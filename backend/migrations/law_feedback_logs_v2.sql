CREATE TABLE IF NOT EXISTS law_feedback_logs (
  log_id BIGINT AUTO_INCREMENT PRIMARY KEY,
  eval_no BIGINT NOT NULL, item_id BIGINT NOT NULL, revision INT NOT NULL,
  previous_text VARCHAR(200) NOT NULL, edited_text VARCHAR(200) NOT NULL,
  selected_law_id VARCHAR(255), candidate_ids TEXT NOT NULL,
  edited_by VARCHAR(255) NOT NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX law_feedback_item (eval_no, item_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- NULL preserves the unknown provenance of pre-migration records.
ALTER TABLE law_feedback_logs
  ADD COLUMN IF NOT EXISTS original_law_id VARCHAR(255) NULL,
  ADD COLUMN IF NOT EXISTS edit_kind VARCHAR(20) NULL;
