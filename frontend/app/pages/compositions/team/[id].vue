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

onMounted(() => {
  if (!teams.value.length) void refreshTeams()
})
</script>

<template>
  <CompositionOwnerList
    :owner="`team:${teamId}`"
    :title="team?.name || t('teams.listTitle')"
    :description="team?.description || undefined"
    :allow-create="canCreate"
  />
</template>
