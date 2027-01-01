export const blank = (row) => Object.values(row).every((v) => !String(v ?? '').trim());

export function columnName(i) {
  let text = '';
  for (let n = i + 1; n; n = Math.floor((n - 1) / 26)) text = String.fromCharCode(65 + ((n - 1) % 26)) + text;
  return text;
}

const normalize = (v) =>
  String(v ?? '')
    .normalize('NFKC')
    .trim()
    .toLowerCase()
    .replace(/[\s*＊：:]/g, '')
    .replace(/\((?:元|人民幣|人民币|小時|小时|課時|课时)\)$/, '');

export function guess(headers, fields) {
  const cells = headers.map(normalize);
  const match = {};
  for (const { key, title, aliases } of fields) {
    const names = [title, key, ...(aliases || [])].map(normalize);
    const i = cells.findIndex((cell, n) => cell && names.includes(cell) && !Object.values(match).includes(n));
    if (i >= 0) match[key] = i;
  }
  return match;
}

export function guessHeader(rows, fields) {
  let count = 0,
    header = 1;
  rows.slice(0, 30).forEach((line, i) => {
    const score = Object.keys(guess(line, fields)).length;
    if (score > count) {
      count = score;
      header = i + 1;
    }
  });
  return header;
}

// Excel quotes cells containing tabs, quotes or line breaks in clipboard text.
export function parseClipboard(text) {
  const raw = text.replace(/\r\n?/g, '\n').replace(/\n$/, '');
  const rows = [[]];
  let quoted = false,
    value = '';
  for (let i = 0; i < raw.length; i++) {
    const c = raw[i];
    if (c === '"' && quoted && raw[i + 1] === '"') {
      value += '"';
      i++;
    } else if (c === '"' && (quoted || !value)) {
      quoted = !quoted;
    } else if (!quoted && (c === '\t' || c === '\n')) {
      rows.at(-1).push(value);
      if (c === '\n') rows.push([]);
      value = '';
    } else value += c;
  }
  if (quoted) throw new Error('資料內的引號不完整，請檢查後重新複製。');
  rows.at(-1).push(value);
  return rows;
}

export function readFile(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error('無法讀取檔案，請重新選擇。'));
    reader.readAsDataURL(file);
  });
}

export async function readPhoto(file) {
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type))
    throw new Error('請選擇 JPG、PNG 或 WebP 圖片。');
  if (file.size > 20_000_000) throw new Error('照片超過 20 MB，請縮小後再上傳。');
  const img = new Image();
  img.src = await readFile(file);
  try {
    await img.decode();
  } catch {
    throw new Error('無法開啟照片，請確認圖片格式。');
  }
  if (file.size <= 5_000_000 && img.width * img.height <= 12_000_000)
    return { file: img.src, filename: file.name };
  const scale = Math.min(1, 2400 / Math.max(img.width, img.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(img.width * scale));
  canvas.height = Math.max(1, Math.round(img.height * scale));
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
  const url = canvas.toDataURL('image/jpeg', 0.89);
  if (url.length > 6_660_000) throw new Error('圖片仍超過 5 MB，請縮小後再選擇。');
  return { file: url, filename: file.name.replace(/\.[^.]+$/, '') + '.jpg', compressed: true };
}
