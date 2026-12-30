<script setup>
defineProps({ logs: Array });
</script>
<template>
  <section class="board scroll">
    <table class="records">
      <thead>
        <tr>
          <th>時間</th>
          <th>動作</th>
          <th>內容</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="r in logs">
          <td>{{ r.stamp }}</td>
          <td>{{ r.action }}</td>
          <td>{{ r.detail }}</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>
