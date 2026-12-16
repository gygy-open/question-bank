<script setup lang="ts">
import CompositionOwnerList from '@/components/composition/CompositionOwnerList.vue'

definePageMeta({ layout: 'default' })
const { t } = useI18n()
</script>

<template>
  <CompositionOwnerList
    owner="me"
    :title="t('nav.myCompositions')"
    :description="t('compositions.myDescription')"
    :allow-create="true"
  />
</template>
