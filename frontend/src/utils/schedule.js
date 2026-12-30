import { UsersRound, BookOpen, GraduationCap, DoorOpen, Layers3 } from 'lucide-vue-next';
export const base = '2026-04-13';
export const types = { group: '班級', teacher: '教師', student: '學生', room: '教室', subject: '科目' };
export const icons = {
  group: UsersRound,
  teacher: BookOpen,
  student: GraduationCap,
  room: DoorOpen,
  subject: Layers3,
};
export const views = ['group', 'teacher', 'student', 'room'];

export const kinds = [
  '班課',
  '早讀',
  '晚輔',
  '自習',
  '一對一',
  '一對二',
  '一對三',
  '考試',
  '活動',
  '個別調課',
];
export const display = (s) => s?.replace(/^示例·/, '') || '';
export const subjectClass = (x) =>
  ({
    語文: 'red',
    數學: 'blue',
    物理: 'purple',
    英語: 'green',
    化學: 'gold',
    自習: 'gray',
    生物: 'green',
    歷史: 'red',
    地理: 'gold',
  })[x.subject] || 'blue';
export const names = (s) => [
  ...new Set(
    String(s || '')
      .split(/[\n、,，;；]/)
      .map((t) => t.trim())
      .filter(Boolean),
  ),
];

export const sourceKeys = {
  pending: '待排課次',
  issues: '核對提示',
  sheets: '工作表',
  changes: '個人調課',
  details: '原表對照',
};
export const registryTabs = ['student', 'teacher', 'class', 'history', 'import'];
