-- Recreate google_maps_id unique index scoped to live (non-deleted) places so
-- soft-deleted places do not permanently block re-creating the same Google place.
DROP INDEX IF EXISTS idx_place_google_maps_id;
CREATE UNIQUE INDEX idx_place_google_maps_id
    ON place(google_maps_id)
    WHERE google_maps_id IS NOT NULL AND deleted_at IS NULL;

-- Prevent duplicate active Sunreis with the same link under concurrent writes.
CREATE UNIQUE INDEX IF NOT EXISTS idx_sunrei_link_active
    ON sunrei(link)
    WHERE link IS NOT NULL AND deleted_at IS NULL;

-- Support SUPERSEDED status for re-extracted YouTube candidates, matching Instagram.
ALTER TABLE youtube_extracted_place
    DROP CONSTRAINT IF EXISTS youtube_extracted_place_review_status_check;
ALTER TABLE youtube_extracted_place
    ADD CONSTRAINT youtube_extracted_place_review_status_check
    CHECK (review_status IN ('PENDING', 'APPROVED', 'REJECTED', 'SUPERSEDED'));

-- Normalize any legacy place rows before adding integrity constraints.
UPDATE place
SET closed_at = COALESCE(closed_at, updated_at, CURRENT_TIMESTAMP)
WHERE is_closed = TRUE AND closed_at IS NULL;

UPDATE place
SET closed_at = NULL, closed_reason = NULL
WHERE is_closed = FALSE AND (closed_at IS NOT NULL OR closed_reason IS NOT NULL);

ALTER TABLE place
    ADD CONSTRAINT place_coordinates_check
    CHECK (latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180);

ALTER TABLE place
    ADD CONSTRAINT place_closure_consistency_check
    CHECK (
        (is_closed = FALSE AND closed_at IS NULL AND closed_reason IS NULL)
        OR (is_closed = TRUE AND closed_at IS NOT NULL)
    );
