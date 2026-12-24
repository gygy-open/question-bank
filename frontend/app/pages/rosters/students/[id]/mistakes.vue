<script setup lang="ts">
// 旧地址:错题本已并入学生详情页。保留 query(name / space),旧的 `?tab=profile` 仍打开学情。
definePageMeta({
  redirect: (to) => ({
    path: `/rosters/students/${to.params.id}`,
    query: { ...to.query, tab: to.query.tab === 'profile' ? undefined : 'mistakes' },
  }),
})
</script>

<template>
  <div />
</template>
