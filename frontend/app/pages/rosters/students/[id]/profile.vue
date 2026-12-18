<script setup lang="ts">
// 学生个人学情入口:与错题本同页(Tabs),这里只做重定向,保留 query(name / space)。
const route = useRoute()
await navigateTo(
  { path: `/rosters/students/${route.params.id}/mistakes`, query: { ...route.query, tab: 'profile' } },
  { replace: true },
)
</script>

<template>
  <div />
</template>
