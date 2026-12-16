<script setup lang="ts">
import { computed, onMounted } from 'vue'
import CompositionOwnerList from '@/components/composition/CompositionOwnerList.vue'

definePageMeta({ layout: 'default' })
const route = useRoute()
const { t } = useI18n()
const { teams, refreshTeams } = useTeams()

const teamId = computed(() => Number(route.params.id))
const team = computed(() => teams.value.find((item) => item.id === teamId.value) ?? null)
const canCreate = computed(() => team.value?.my_role === 'editor' || team.value?.my_role === 'manager')
// 关联题库团队以题库命名且无简介，缺省时说明来源，避免误认为是题库本身
const description = computed(() => {
  if (team.value?.description) return team.value.description
  if (team.value?.is_legacy) {
    return t('teams.legacyPageDescription', { bank: team.value.legacy_subject_name || team.value.name })
  }
  return undefined
})

onMounted(() => {
  if (!teams.value.length) void refreshTeams()
})
</script>

<template>
  <CompositionOwnerList
    :owner="`team:${teamId}`"
    :title="team?.name || t('teams.listTitle')"
    :description="description"
    :allow-create="canCreate"
  />
</template>
