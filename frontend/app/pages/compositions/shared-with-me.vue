<script setup lang="ts">
import CompositionOwnerList from '@/components/composition/CompositionOwnerList.vue'

definePageMeta({ layout: 'default' })
const { t } = useI18n()
</script>

<template>
  <CompositionOwnerList
    owner="shared-with-me"
    :title="t('nav.sharedWithMe')"
    :description="t('compositions.sharedWithMeDescription')"
    :allow-create="false"
  />
</template>
