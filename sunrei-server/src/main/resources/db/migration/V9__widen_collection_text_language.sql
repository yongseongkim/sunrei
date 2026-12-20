-- Allow multi-language BCP-47 OCR tags (e.g. "ko-KR,ja-JP,en-US") in collection text tables.
ALTER TABLE youtube_video_text
    ALTER COLUMN language TYPE VARCHAR(64);

ALTER TABLE instagram_post_text
    ALTER COLUMN language TYPE VARCHAR(64);
