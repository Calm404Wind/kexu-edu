"""Prepare the isolated local V2 trial from synthetic records only."""
from datetime import date, timedelta
import os
from pathlib import Path
import secrets
import shutil
import sys
import tempfile

import core
import forms_examples
from forms_preview import provision

TRIAL = 'edu_trial_portal'
ROOT = core.HOME / 'portal-preview'
SAMPLES = ROOT / 'samples'
GROUPS = ('中考全科 A 班', '中考全科 B 班', '高考綜合班')
ROOMS = ('301 教室', '302 教室', '201 教室')
ACCOUNTS = {
    'demo': ('測試管理員', 'admin', '', ''),
    'review': ('測試校長', 'director', '', ''),
    'office': ('測試教務', 'academic', '', ''),
    'mentor': ('測試班主任', 'mentor', '', GROUPS[0]),
    'teacher': ('測試教師', 'teacher', '林老師', ''),
    'finance': ('測試財務', 'finance', '', ''),
    'reception': ('測試接待', 'reception', '', ''),
    'store': ('測試倉管', 'store', '', ''),
    'editor': ('測試宣傳', 'editor', '', ''),
}


def build_examples():
    # Only newly generated, fictitious worksheets go to the web directory.
    with tempfile.TemporaryDirectory() as temp:
        excel, paper = forms_examples.build(Path(temp), date.today().strftime('%Y-%m'))
        shutil.copyfile(excel, ROOT/'dist'/'example.xlsx')
        shutil.copyfile(paper, ROOT/'dist'/'example.png')


def classes(c, today):
    import main
    year = today.year if today.month >= 9 else today.year - 1
    school_year = f'{year}–{year + 1}'
    term = '春季學期' if 2 <= today.month <= 8 else '秋季學期'
    c.execute('UPDATE portal_school SET school_year=%s,term=%s WHERE id=1', (school_year, term))
    for teacher in ('林老師', '周老師', '陳老師', '吳老師', '張老師', '李老師'):
        main.register(c, 'teacher', teacher)
    rosters = []
    for i, (group, room, count, cap, mentor) in enumerate(zip(
        GROUPS, ROOMS, (18, 12, 8), (24, 24, 12), ('陳老師', '吳老師', '張老師')
    )):
        main.register(c, 'group', group)
        main.register(c, 'room', room)
        c.execute('INSERT INTO room_setting(room,size,has_board,has_camera) VALUES(%s,%s,%s,%s)',
                  (room, 'large' if i < 2 else 'small', i < 2, i < 2))
        c.execute('''INSERT INTO class_profile(class_name,year,term,starts,ends,course,advisor,capacity)
                     VALUES(%s,%s,%s,%s,%s,%s,%s,%s)''',
                  (group, school_year, term, date(year, 9, 1), date(year+1, 8, 31),
                   '中考全科班' if i < 2 else '高考綜合班', mentor, cap))
        students = [f'S{i+1}{j:02}' for j in range(1, count+1)]
        for j, student in enumerate(students, 1):
            main.register(c, 'student', student)
            c.execute('''INSERT INTO person_profile(kind,name,real_name,grade,year)
                         VALUES('student',%s,%s,%s,%s)''',
                      (student, f'示例學員 {i+1}{j:02}', '初三' if i < 2 else '高三', school_year))
        c.execute('INSERT INTO home_group VALUES(%s,%s)', (group, students))
        rosters.append(students)
    return rosters


def lessons(c, today, rosters):
    import main
    import finance
    monday = today - timedelta(days=today.weekday())
    slots = (
        (0, '08:00', '10:00', '數學', '林老師'),
        (1, '08:30', '09:30', '英語', '周老師'),
        (2, '10:15', '11:15', '物理', '張老師'),
        (0, '11:20', '12:05', '語文', '陳老師'),
        (1, '14:00', '15:00', '數學', '林老師'),
        (2, '15:20', '16:20', '化學', '李老師'),
        (0, '16:30', '17:15', '英語', '吳老師'),
    )
    for day in range(14):
        when = monday + timedelta(days=day)
        if when.weekday() >= 5 and when != today:
            continue
        for n, (i, start, end, subject, teacher) in enumerate(slots):
            item = dict(date=when.isoformat(), start=start, end=end, subject=subject, teacher=teacher,
                        group=GROUPS[i], room=ROOMS[i], students=rosters[i], note='測試課次')
            main.remember(c, item)
            lesson = main.E.create_lesson(c, item)['id']
            if when == today and n == 6 or day == 11 and n == 5:
                c.execute('UPDATE lesson SET published=false WHERE id=%s', (lesson,))
            if when != today or n > 2:
                continue
            # The first two entries match the fictional payroll worksheets.
            approved = n < 2
            qty = 2 if n == 0 else 1
            c.execute('''INSERT INTO teaching_record(lesson_id,teacher,actual_start,actual_end,minutes,
                         status,saved_by,submitted_at,approved_at,reviewed_by)
                         SELECT id,teacher,lower(slot),upper(slot),%s,%s,'demo',now(),
                                CASE WHEN %s THEN now() END,%s FROM lesson WHERE id=%s''',
                      (qty*60, 'approved' if approved else 'submitted', approved,
                       'review' if approved else None, lesson))
            c.execute("""INSERT INTO attendance(lesson_id,student,status)
                         SELECT lesson_id,student,'present' FROM lesson_member WHERE lesson_id=%s""",
                      (lesson,))
            if approved:
                finance._entry(c, dict(lesson_id=lesson, qty=qty, amount=qty*150, note='示例課酬'),
                               {'username': 'finance'}, 'pay')
    for i, students in enumerate(rosters, 1):
        account = finance._contract(c, dict(code=f'TRIAL-{i}', student=students[0], subject='全科',
                                    unit='課時', qty=10, amount=1200, note='虛構合同'), {'username': 'office'})
        finance._entry(c, dict(account=account['id'], proof=f'TRIAL-R{i}', qty=10,
                               amount=1200, note='虛構收款'), {'username': 'finance'}, 'receipt')


def seed():
    if not core.portal_preview() or os.getenv('EDU_LAN_IP'):
        raise RuntimeError('統一入口範例僅供本機獨立測試庫。')
    import main
    import auth
    main.init()
    with core.db() as c:
        if c.info.dbname != TRIAL or c.info.user != core.PREVIEWS[TRIAL][0]:
            raise RuntimeError('測試庫或使用者不符。')
        core.lock_write(c)
        if c.execute('SELECT 1 FROM staff_account LIMIT 1').fetchone():
            return
        today = c.execute('SELECT current_date AS today').fetchone()['today']
        rosters = classes(c, today)
        lessons(c, today, rosters)
        lines = ['課序 V2.0 · 獨立測試庫', 'http://127.0.0.1:8793/', '僅供本機試用，請勿填寫真實資料。', '']
        for username, (label, role, teacher, group) in ACCOUNTS.items():
            password = secrets.token_urlsafe(12)
            c.execute('''INSERT INTO staff_account(username,display_name,role,teacher,class_name,secret,must_change)
                         VALUES(%s,%s,%s,%s,%s,%s,false)''',
                      (username, label, role, teacher, group, auth.pwd.hash(password)))
            lines.append(f'{label}    {username}    {password}')
        core.audit(c, '初始化課序 V2.0', '獨立試用環境，僅含虛構資料')
        SAMPLES.mkdir(parents=True, exist_ok=True)
        with (SAMPLES/'測試帳號.txt').open('x', encoding='utf-8-sig') as file:
            file.write('\n'.join(lines))


def seed_admissions():
    """Add a single synthetic cohort to new and existing empty portal trials."""
    if not core.portal_preview() or os.getenv('EDU_LAN_IP') or os.getenv('EDU_PORT') != '8793':
        raise RuntimeError('招生範例僅供本機獨立測試庫。')
    import admissions
    with core.db() as c:
        if c.info.dbname != TRIAL or c.info.user != core.PREVIEWS[TRIAL][0]:
            raise RuntimeError('測試庫或使用者不符。')
        core.lock_write(c)
        if c.execute('SELECT 1 FROM admission_case LIMIT 1').fetchone():
            return
        # Existing trials may have disabled or reassigned their original accounts.
        staff = {u['username']: u for u in c.execute("""
            SELECT username,role FROM staff_account WHERE active AND NOT must_change
              AND (username,role) IN (('demo','admin'),('office','academic'),('reception','reception'))
        """)}
        office = staff.get('office') or staff.get('demo')
        if not office:
            return
        reception = staff.get('reception') or office
        today = c.execute('SELECT current_date AS d').fetchone()['d']
        exam_year = today.year + (today.month >= 9)

        def day(offset):
            return (today + timedelta(days=offset)).isoformat()

        def prospect(label, track, source, offset, note, owner=reception, consent=True):
            data = dict(name='示例考生' + label, exam_year=exam_year, track=track,
                        program='中考全科班' if track == '中考' else '高考綜合班',
                        guardian='示例家長' + label, relation='家長', phone='', source=source,
                        owner=owner['username'], first_day=day(offset), consent=consent, note=note)
            return admissions.create_case(c, data, reception)

        def record(row, action, **fields):
            return admissions.act(c, row['id'], action, dict(fields, version=row['version']),
                                  staff[row['owner']])

        signed = prospect('甲', '中考', '家長介紹', -9, '想了解中考全科 A 班的課程安排。', office)
        signed = record(signed, 'visit', day=day(-2), note='已到校核對班型與上課時間。')
        code = f"TRIAL-ZS-{signed['id']:05d}"
        while c.execute('SELECT 1 FROM finance_contract WHERE code=%s', (code,)).fetchone():
            code += '-A'
        record(signed, 'sign', day=day(-1), code=code, subject='全科', unit='期', qty='1',
               amount='6800.00', note='虛構合同，待教務核對學籍並分班。')

        visited = prospect('乙', '高考', '官網', -7, '希望了解高考綜合班選科安排。', office)
        record(visited, 'visit', day=day(-1), note='家庭已到訪，稍後再確認選科。')
        future = prospect('丙', '中考', '電話諮詢', -3, '詢問中考全科 B 班的作息。')
        record(future, 'book', appointment=day(2)+'T10:30', note='家長和考生一起到訪。')
        booked = prospect('丁', '高考', '小紅書', -2, '想了解復讀一年的學習安排。')
        record(booked, 'book', appointment=day(0)+'T15:00', note='預約在前台接待。')
        later = prospect('戊', '中考', '微信視頻號', -4, '詢問課後輔導和答疑時間。')
        record(later, 'follow', day=day(-1), note='已說明答疑時段，兩天後再聯絡。', next_day=day(1))
        due = prospect('己', '中考', '官網', -3, '想核對入學需準備的資料。')
        record(due, 'follow', day=day(-1), note='已提供資料清單，約好隔天回覆。', next_day=day(0))
        prospect('庚', '高考', '未知', 0, '首次來電了解高考綜合班，暫不安排主動回訪。', consent=False)


def _sample_lesson(title, rows):
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    book = Workbook()
    sheet = book.active
    sheet.title = '課序試用'
    sheet.append([title])
    sheet.merge_cells('A1:C1')
    sheet.append(['序號', '題目或任務', '作答記錄'])
    for i, text in enumerate(rows, 1):
        sheet.append([i, text, ''])
    for col, width in zip('ABC', (10, 65, 28)):
        sheet.column_dimensions[col].width = width
    for n, row in enumerate(sheet.rows, 1):
        sheet.row_dimensions[n].height = 34 if n <= 2 else 58
        for cell in row:
            cell.font = Font(name='Microsoft JhengHei', size=14 if n == 1 else 11,
                             bold=n <= 2, color='FFFFFF' if n == 1 else '1A355C')
            cell.fill = PatternFill('solid', fgColor='305BC9' if n == 1 else ('EDF3FC' if n % 2 == 0 else 'FFFFFF'))
            cell.alignment = Alignment(vertical='center', wrap_text=True, indent=1)
    sheet.freeze_panes = 'B3'
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def seed_warehouse():
    """One-time stock and document examples, confined to the isolated local portal."""
    if not core.portal_preview() or os.getenv('EDU_LAN_IP') or os.getenv('EDU_PORT') != '8793':
        raise RuntimeError('倉庫範例僅供本機獨立測試庫。')
    import warehouse as wh
    import warehouse_files
    with core.db() as c:
        if c.info.dbname != TRIAL or c.info.user != core.PREVIEWS[TRIAL][0]:
            raise RuntimeError('測試庫或使用者不符。')
        core.lock_write(c)
        if c.execute('SELECT 1 FROM warehouse_item LIMIT 1').fetchone():
            return
        user = c.execute("""SELECT username,role FROM staff_account WHERE active AND NOT must_change
              AND (username,role) IN (('demo','admin'),('store','store'))
              ORDER BY (username='store') DESC LIMIT 1""").fetchone()
        if not user:
            return
        groups = {x['name'] for x in c.execute("SELECT name FROM resource WHERE kind='group'")}
        rooms = {x['name'] for x in c.execute("SELECT name FROM resource WHERE kind='room'")}
        def create(kind, code, title, edition, location, qty, subject='', minimum=0, room='', **extra):
            record = wh.save_item(c, dict(kind=kind,code=code,title=title,edition=edition,
                 subject=subject,location=location,minimum=minimum,room=room if room in rooms else '',extra=extra))
            if qty:
                record = wh.move(c, dict(kind='in',item_id=record['id'],version=record['version'],
                                 qty=qty,note='試用庫初始入庫'))
            return record

        def file(item, title, questions, shared):
            warehouse_files.save_file(c, dict(item_id=item['id'],document=title,filename=title+'.xlsx',
                        note='本機試用資料',shared=shared),_sample_lesson(title, questions))

        token = core.current_user.set(user)
        try:
            create('device','EQ-302-01','教學一體機','65 吋','講台',1,room=ROOMS[1],保管部門='教務處')
            camera = create('device','EQ-301-02','便攜攝影機','HD-200','器材櫃',1,room=ROOMS[0],配件='三腳架、收納袋')
            wh.move(c,dict(kind='loan',item_id=camera['id'],version=camera['version'],qty=1,
                           recipient='示例教師 · 林老師',note='課堂錄製試用'))
            create('device','EQ-301-01','無線麥克風','U-2','器材櫃',1,room=ROOMS[0],配件='充電線')
            material = create('material','ZY-EN-01','英語閱讀課堂任務單','第二版','電子資料',0,'英語',適用年級='初三')
            tasks = ['選一篇課文，寫出主題句。','整理兩個表示轉折的連接詞，並用英文各造一句。']
            file(material,'閱讀任務單',tasks,False)
            file(material,'閱讀任務單',tasks+['用三句英文向同桌介紹文章內容。'],True)
            paper = create('exam','SJ-MA-01','中考數學單元測試','A 卷','試卷櫃 01',6,'數學',10,試卷狀態='未開考')
            file(paper,'函數單元測試',['求直線 y = 2x + 3 與兩軸的交點。','求 y = x² − 4x + 1 的最小值。'],False)
            physics = create('book','JC-PH-01','高考物理專題訓練','2027 版','教材區 B-01',12,'物理',3)
            create('book','JC-EN-02','中考英語閱讀精練','2027 版','教材區 A-02',24,'英語',5)
            maths = create('book','JC-MA-01','中考數學總複習','2027 版','教材區 A-01',40,'數學',8,採購批次='示例 01',適用年級='初三')
            file(maths,'數學配套練習',['解方程 3x + 5 = 23。','試用兩種方法計算 99 × 101。','在座標系中畫出 y = x − 2。'],True)
            for group, item in zip(GROUPS, (maths, maths, physics)):
                if group in groups:
                    wh.save_plan(c,dict(class_name=group,item_id=item['id'],per_student=1))
        finally:
            core.current_user.reset(token)


if __name__ == '__main__':
    if sys.argv[1:] == ['--examples']:
        build_examples()
    elif len(sys.argv) == 1:
        for key in ('EDU_LAN_IP', 'EDU_ALLOW_NET', 'EDU_HOST'):
            os.environ.pop(key, None)
        os.environ.update(EDU_PORT='8793', EDU_DAILY='0')
        provision(TRIAL)
        seed()
        seed_admissions()
        seed_warehouse()
    else:
        raise SystemExit('usage: portal_preview.py [--examples]')
