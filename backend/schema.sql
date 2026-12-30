-- 此系統只處理校區本地時間（Asia/Shanghai），時間精度為分鐘。
-- [開始, 結束) 代表 10:00 結束時，下一節可以從 10:00 開始。
CREATE EXTENSION IF NOT EXISTS btree_gist WITH SCHEMA public;

CREATE TABLE IF NOT EXISTS lesson (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slot tsrange NOT NULL,
    subject text NOT NULL CHECK (btrim(subject) <> ''),
    kind text NOT NULL CHECK (kind IN
        ('班課','自習','晚輔','早讀','一對一','一對二','一對三','考試','活動','個別調課')),
    teacher text NOT NULL DEFAULT '',
    room text NOT NULL DEFAULT '',
    class_name text NOT NULL DEFAULT '',
    source text NOT NULL DEFAULT '',
    note text NOT NULL DEFAULT '',
    origin_id bigint REFERENCES lesson(id),
    version integer NOT NULL DEFAULT 1 CHECK (version > 0),
    cancelled_at timestamptz,
    UNIQUE (id, slot),
    CHECK (origin_id IS DISTINCT FROM id),
    CHECK (NOT isempty(slot) AND lower_inc(slot) AND NOT upper_inc(slot)
        AND NOT lower_inf(slot) AND NOT upper_inf(slot)
        AND lower(slot)::date = upper(slot)::date
        AND date_trunc('minute',lower(slot)) = lower(slot)
        AND date_trunc('minute',upper(slot)) = upper(slot))
);
CREATE INDEX IF NOT EXISTS lesson_by_day ON lesson (lower(slot)) WHERE cancelled_at IS NULL;
CREATE INDEX IF NOT EXISTS lesson_by_origin ON lesson (origin_id) WHERE origin_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS lesson_member (
    lesson_id bigint NOT NULL REFERENCES lesson(id),
    student text NOT NULL CHECK (btrim(student) <> ''),
    replaced_by bigint,
    PRIMARY KEY (lesson_id, student),
    FOREIGN KEY (replaced_by, student) REFERENCES lesson_member(lesson_id, student),
    CHECK (replaced_by IS DISTINCT FROM lesson_id)
);
CREATE INDEX IF NOT EXISTS member_by_replacement ON lesson_member (replaced_by)
    WHERE replaced_by IS NOT NULL;

CREATE TABLE IF NOT EXISTS teacher_rest (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slot tsrange NOT NULL,
    teacher text NOT NULL CHECK (btrim(teacher) <> ''),
    reason text NOT NULL DEFAULT '',
    cancelled_at timestamptz,
    UNIQUE (id, slot, teacher),
    CHECK (NOT isempty(slot) AND lower_inc(slot) AND NOT upper_inc(slot)
        AND NOT lower_inf(slot) AND NOT upper_inf(slot)
        AND lower(slot)::date = upper(slot)::date
        AND date_trunc('minute',lower(slot)) = lower(slot)
        AND date_trunc('minute',upper(slot)) = upper(slot))
);
CREATE INDEX IF NOT EXISTS rest_by_day ON teacher_rest (lower(slot)) WHERE cancelled_at IS NULL;

-- 每筆記錄只描述一項有效的資源佔用。教師休息和授課使用相同的資源類別。
CREATE TABLE IF NOT EXISTS resource_booking (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    resource_type text NOT NULL CHECK (resource_type IN ('班級','教師','學生','教室')),
    resource text NOT NULL CHECK (btrim(resource) <> ''),
    slot tsrange NOT NULL,
    lesson_id bigint,
    rest_id bigint,
    FOREIGN KEY (lesson_id, slot) REFERENCES lesson(id, slot),
    FOREIGN KEY (rest_id, slot, resource) REFERENCES teacher_rest(id, slot, teacher),
    CHECK (num_nonnulls(lesson_id, rest_id) = 1),
    CHECK (rest_id IS NULL OR resource_type = '教師'),
    CONSTRAINT no_double_booking EXCLUDE USING gist (
        resource_type WITH =, resource WITH =, slot WITH &&
    )
);
CREATE INDEX IF NOT EXISTS booking_by_lesson ON resource_booking (lesson_id);
CREATE INDEX IF NOT EXISTS booking_by_rest ON resource_booking (rest_id) WHERE rest_id IS NOT NULL;
-- Imported trials predate this workflow and remain visible. Each new draft still reserves all resources.
ALTER TABLE lesson ADD COLUMN IF NOT EXISTS published boolean NOT NULL DEFAULT true;

