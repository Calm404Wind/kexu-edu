<script setup>
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-vue-next';
import { add, mon, today, weekTitle, validDay } from '../../utils/date.js';
import { base } from '../../utils/schedule.js';
defineProps({ week: { type: String, required: true }, disabled: Boolean, trial: Boolean });
const emit = defineEmits(['week']);
function select(e) {
  if (validDay(e.target.value)) emit('week', mon(e.target.value));
  else e.target.value = e.target.defaultValue;
}
</script>
<template>
  <div class="datebar">
    <button
      type="button"
      class="btn weekjump"
      :disabled="disabled"
      @click="emit('week', trial && week !== base ? base : mon(today()))"
    >
      {{ trial && week !== base ? '試排週' : '本週' }}
    </button>
    <button
      type="button"
      class="bare"
      title="上一週"
      aria-label="上一週"
      :disabled="disabled || !validDay(add(week, -7))"
      @click="emit('week', add(week, -7))"
    >
      <ChevronLeft />
    </button>
    <label class="datepicker"
      ><CalendarDays />{{ weekTitle(week)
      }}<input
        type="date"
        :value="week"
        min="2001-01-01"
        max="2098-12-31"
        aria-label="跳到日期"
        :disabled="disabled"
        @change="select"
    /></label>
    <button
      type="button"
      class="bare"
      title="下一週"
      aria-label="下一週"
      :disabled="disabled || !validDay(add(week, 7))"
      @click="emit('week', add(week, 7))"
    >
      <ChevronRight />
    </button>
  </div>
</template>
