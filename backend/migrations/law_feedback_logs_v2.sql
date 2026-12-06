CREATE TABLE IF NOT EXISTS law_feedback_logs (
  log_id BIGINT AUTO_INCREMENT PRIMARY KEY,
  eval_no BIGINT NOT NULL, item_id BIGINT NOT NULL, revision INT NOT NULL,
  previous_text VARCHAR(200) NOT NULL, edited_text VARCHAR(200) NOT NULL,
  selected_law_id VARCHAR(255), candidate_ids TEXT NOT NULL,
  edited_by VARCHAR(255) NOT NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX law_feedback_item (eval_no, item_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Both servers support prepared DDL. Preserve earlier rows and partially upgraded tables.
SET @law_add_columns = (
  SELECT CONCAT_WS(', ',
    IF(COUNT(CASE WHEN COLUMN_NAME = 'original_law_id' THEN 1 END) = 0,
       'ADD COLUMN original_law_id VARCHAR(255) NULL', NULL),
    IF(COUNT(CASE WHEN COLUMN_NAME = 'edit_kind' THEN 1 END) = 0,
       'ADD COLUMN edit_kind VARCHAR(20) NULL', NULL))
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'law_feedback_logs'
);
SET @law_ddl = IF(@law_add_columns = '', 'DO 0',
                  CONCAT('ALTER TABLE law_feedback_logs ', @law_add_columns));
PREPARE law_migration FROM @law_ddl;
EXECUTE law_migration;
DEALLOCATE PREPARE law_migration;
