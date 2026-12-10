<script setup lang="ts">
definePageMeta({ layout: 'settings', keepalive: false })

const { sections } = useSettingsSections()
await navigateTo(`/settings/${sections.value[0]?.key ?? 'account'}`, { replace: true })
</script>

<template><div /></template>
