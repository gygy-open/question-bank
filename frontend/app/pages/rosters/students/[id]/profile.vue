<script setup lang="ts">
// 旧地址:学情是学生详情页的默认标签。保留 query(name / space)。
definePageMeta({
  redirect: (to) => ({
    path: `/rosters/students/${to.params.id}`,
    query: { ...to.query, tab: undefined },
  }),
})
</script>

<template>
  <div />
</template>
