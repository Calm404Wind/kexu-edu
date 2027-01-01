'use strict';
(function () {
  const id = key => document.getElementById(key);
  const form = id('request-form');
  if (!form) return; // The prospectus replaces a discontinued class with a return link.
  const button = id('send-request');
  const message = id('request-message');
  const retry = id('retry-config');
  const summary = id('summary');
  const course = id('consult-course');
  const phone = id('contact-phone');
  const year = id('exam-year');
  const yearNote = id('year-note');
  const tags = familyTags(new URLSearchParams());
  let programs = [];
  let previous = null;
  let busy = false;

  function questions() {
    return Array.from(summary.querySelectorAll('li'), li => li.textContent);
  }

  function updateChoice() {
    const count = questions().length;
    id('request-course').textContent = summary.querySelector('h3')?.textContent || '';
    id('request-count').textContent = count ? '已选 ' + count + ' 个问题 · 修改' : '添加问题（选填）';
    id('request-count').classList.toggle('too-many', count > 10);
    if (count > 10) id('request-count').textContent = '已选 ' + count + ' 个，最多 10 个 · 修改';
  }

  new MutationObserver(updateChoice).observe(summary, { childList: true });
  updateChoice();

  async function request(url, options) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const response = await fetch(url, {
        mode: 'same-origin', credentials: 'omit', cache: 'no-store', redirect: 'error',
        signal: controller.signal, ...options
      });
      const data = await response.json();
      if (!response.ok) return { message: data.message };
      return data;
    } finally {
      clearTimeout(timeout);
    }
  }

  async function configure() {
    retry.hidden = true;
    button.disabled = true;
    message.textContent = '';
    try {
      const info = await request('./config');
      if (!info.programs?.length || info.available === false || !Number.isInteger(info.exam_year)
          || !course.options.length || !summary.querySelector('h3')) throw new Error();
      programs = info.programs;
      const labels = {
        website: '官网', xhs: '小红书', video: '微信视频号', wechat_article: '微信公众号',
        offline: '线下海报', referral: '朋友介绍', parent: '家长介绍', phone: '电话', walkin: '到校咨询'
      };
      const source = id('declared-source');
      source.options.length = 1;
      for (const { key, label } of info.channels) {
        if (key !== 'unknown') source.add(new Option(labels[key] || label, key));
      }
      if (window.HB.year !== (info.exam_year - 1) + '–' + info.exam_year) {
        message.textContent = '招生学年已更新，请刷新页面并核对考试年份。';
        return;
      }
      year.replaceChildren();
      for (let n = Math.max(2000, info.exam_year - 1); n <= Math.min(2099, info.exam_year + 3); n++) {
        year.add(new Option(n + ' 年', n, n === info.exam_year, n === info.exam_year));
      }
      year.onchange = () => {
        const selected = Number(year.value);
        const other = info.exam_year !== selected;
        yearNote.classList.toggle('other-year', other);
        yearNote.textContent = other
          ? '您选择的是 ' + (selected - 1) + '–' + selected + ' 学年。本页班型和课表供参考，仅登记咨询意向，开班情况请向招生老师确认。'
          : '本简章对应 ' + window.HB.year + ' 学年，参加 ' + selected + ' 年考试。';
      };
      year.onchange();
      button.disabled = false;
    } catch {
      message.textContent = '暂时无法读取班型，请稍后重试。';
      retry.hidden = false;
    }
  }
  retry.onclick = configure;
  configure();

  for (const input of [phone, id('student-name'), id('guardian-name')]) {
    input.addEventListener('input', () => input.setCustomValidity(''));
  }
  function collect() {
    const value = field => id(field).value.trim();
    const number = phone.value.normalize('NFKC').trim();
    for (const field of ['student-name', 'guardian-name']) {
      id(field).setCustomValidity(value(field) ? '' : '请输入姓名。');
    }
    const validPhone = /^\+?[0-9() -]+$/.test(number) && /^[0-9]{7,15}$/.test(number.replace(/\D/g, ''));
    phone.setCustomValidity(validPhone ? '' : '联系电话应含 7 至 15 位数字。');
    if (!form.reportValidity()) return;

    const selected = questions();
    if (selected.length > 10 || selected.some(q => [...q].length > 120)) {
      message.textContent = '请修改所选问题，最多 10 个，每个不超过 120 字。';
      id('request-count').focus();
      return;
    }
    const program = getClass(course.value);
    if (!program || !programs.some(p => p.id === program.id)) {
      message.textContent = '该班型暂时无法咨询，请重新选择。';
      course.focus();
      return;
    }
    const combo = id('c-primary').value + id('c-pair').value;
    return {
      program_id: program.id, exam_year: Number(value('exam-year')),
      name: value('student-name'), guardian: value('guardian-name'), phone: number,
      relation: value('contact-relation'), privacy: id('privacy-ok').checked, consent: id('callback-ok').checked,
      questions: selected, subjects: program.choice ? subjectList(combo).join('、') : '', note: value('contact-note'),
      utm_source: tags.get('utm_source') || 'website', utm_campaign: tags.get('utm_campaign') || '',
      utm_content: tags.get('utm_content') || '', declared_source: value('declared-source'),
      website: value('contact-website')
    };
  }

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (busy || button.disabled || form.hidden) return;
    message.textContent = '';
    const data = collect();
    if (!data) return;
    busy = button.disabled = id('contact-fields').disabled = true;
    document.querySelector('.entry').inert = id('reset').disabled = true;
    button.textContent = '正在提交…';
    try {
      // A lost response can be retried without creating another inquiry.
      const body = JSON.stringify(data);
      if (previous?.body !== body) previous = { body, id: crypto.randomUUID() };
      const result = await request('./submit', {
        method: 'POST', headers: { 'X-Edu': 'local', 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...data, request_id: previous.id })
      });
      if (!result.ok || !result.receipt) {
        message.textContent = result.message || '未收到回执，请保持资料不变再试一次。';
        return;
      }
      previous = null;
      id('receipt-year').textContent = (data.exam_year - 1) + '–' + data.exam_year + ' 学年 · ' + data.exam_year + ' 年考试';
      form.reset();
      year.onchange();
      form.hidden = true;
      id('request-title').textContent = '咨询回执';
      id('receipt').textContent = '回执编号　' + result.receipt;
      id('confirmed').hidden = false;
      id('confirmed').focus();
    } catch {
      message.textContent = '暂时无法确认是否提交成功。请保持资料不变，点击重试，无需重复填写。';
    } finally {
      busy = button.disabled = id('contact-fields').disabled = false;
      document.querySelector('.entry').inert = id('reset').disabled = false;
      button.textContent = form.hidden ? '提交咨询' : '重试提交';
    }
  });

  id('another-request').onclick = () => {
    // Clear questions selected for other programmes as well as the current one.
    form.dispatchEvent(new Event('new-inquiry'));
    id('confirmed').hidden = true;
    id('receipt').textContent = '';
    id('request-title').textContent = '提交咨询';
    form.hidden = false;
    id('student-name').focus();
  };
})();
