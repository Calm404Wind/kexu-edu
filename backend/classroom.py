"""教室設備與開課時的拍照規則。"""
from fastapi import APIRouter

import core
import engine as E

router = APIRouter(prefix="/api/classrooms")


def init(c):
    c.execute("""
        CREATE TABLE IF NOT EXISTS room_setting (
            room text PRIMARY KEY,
            kind text NOT NULL DEFAULT 'room' CHECK (kind = 'room'),
            size text NOT NULL CHECK (size IN ('large','small')),
            has_board boolean NOT NULL,
            has_camera boolean NOT NULL,
            version integer NOT NULL DEFAULT 1 CHECK (version > 0),
            FOREIGN KEY (kind,room) REFERENCES resource(kind,name)
        )
    """)


def photo_policy(c, lesson):
    """Resolve once when the teacher signs. Later equipment edits must not alter old records."""
    if lesson["kind"] == "一對一" or (lesson["kind"] == "個別調課" and len(lesson["students"]) == 1):
        return False, "一對一或單人個別調課免拍。"
    setting = c.execute(
        "SELECT size,has_board,has_camera FROM room_setting WHERE room=%s", (lesson["room"],)
    ).fetchone()
    if not setting:
        return True, "教室設備尚未設定，預設須拍照。"
    if setting["size"] == "small" and not setting["has_board"]:
        return False, "無一體機的小教室免拍。"
    if not setting["has_board"] or not setting["has_camera"]:
        return True, "本課須拍照，教室設備不齊時請登記原因。"
    return True, "請使用教室一體機拍攝一張課堂照片。"


@router.get("")
def settings():
    core.require("academic")
    with core.db() as c:
        return c.execute(
            "SELECT room,size,has_board,has_camera,version FROM room_setting ORDER BY room"
        ).fetchall()


@router.put("")
def save(data: dict):
    core.require("academic")
    room = E._text(data.get("room"), "教室", required=True)
    size = data.get("size")
    board, camera = data.get("has_board"), data.get("has_camera")
    if size not in ("small", "large") or type(board) is not bool or type(camera) is not bool:
        raise E.ScheduleError("請選擇教室類型，並確認是否配有一體機和攝影頭。")
    with core.db() as c:
        core.lock_write(c)
        existing = c.execute("""
            SELECT COALESCE(s.version,0) AS version
            FROM resource r LEFT JOIN room_setting s ON r.name=s.room
            WHERE r.kind='room' AND r.name=%s
        """, (room,)).fetchone()
        if not existing:
            raise E.ScheduleError("請先建立教室。", 404)
        if type(data.get("version")) is not int or data["version"] != existing["version"]:
            raise E.ScheduleError("教室設定已變更，請關閉視窗並重新載入。", 409)
        result = c.execute("""
            INSERT INTO room_setting(room,size,has_board,has_camera) VALUES(%s,%s,%s,%s)
            ON CONFLICT (room) DO UPDATE SET size=excluded.size,has_board=excluded.has_board,
                has_camera=excluded.has_camera,version=room_setting.version+1
            RETURNING room,size,has_board,has_camera,version
        """, (room, size, board, camera)).fetchone()
        core.audit(c, "設定教室設備", f"{room} · {'大' if size=='large' else '小'}教室 · "
                   f"{'有' if board else '無'}一體機 · {'有' if camera else '無'}攝影頭")
        return result
