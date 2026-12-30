<script setup>
import { ChevronLeft, ChevronRight, Clock3 } from 'lucide-vue-next';
import { add, time, weekTitle } from '../utils/date.js';
defineProps({ db: Object, week: String });
const emit = defineEmits(['week', 'dialog']);
</script>
<template>
  <div class="datebar mini">
    <button class="btn" aria-label="上一週" @click="emit('week', add(week, -7))"><ChevronLeft /></button>
    {{ weekTitle(week) }}
    <button class="btn" aria-label="下一週" @click="emit('week', add(week, 7))"><ChevronRight /></button>
  </div>
  <section class="board scroll">
    <table class="records">
      <thead>
        <tr>
          <th>教師</th>
          <th>日期</th>
          <th>時段</th>
          <th>原因</th>
          <th></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="x in db.rests" :key="x.id">
          <td>{{ x.teacher }}</td>
          <td>{{ x.date }}</td>
          <td>{{ time(x) }}</td>
          <td>{{ x.reason }}</td>
          <td><button class="text" @click="emit('dialog', 'unrest', x)">解除禁排</button></td>
        </tr>
      </tbody>
    </table>
    <div v-if="!db.rests.length" class="empty">
      <Clock3 />
      <h3>尚未設定本週的禁排時段</h3>
      <p>請確認休息、會議或請假的起訖時間，再設定教師禁排。</p>
      <button class="btn primary" @click="emit('dialog', 'rest')">新增禁排</button>
    </div>
  </section>
</template>
