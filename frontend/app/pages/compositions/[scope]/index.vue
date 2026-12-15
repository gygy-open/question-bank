<script setup lang="ts">
import { onMounted } from 'vue'
import { Spinner } from '@/components/ui/spinner'

definePageMeta({ layout: 'default' })

const route = useRoute()
const router = useRouter()
const { currentSubjectId } = useSubjectContext()
const { teams, refreshTeams } = useTeams()

onMounted(async () => {
  const seg = String(route.params.scope ?? '')
  if (/^\d+$/.test(seg)) {
    await router.replace(`/compositions/personal/${seg}`)
    return
  }
  if (seg === 'shared') {
    if (!teams.value.length) {
      await refreshTeams().catch(() => {})
    }
    const legacy = teams.value.find((t) => t.legacy_subject_id === currentSubjectId.value)
    if (legacy) {
      await router.replace(`/compositions/team/${legacy.id}`)
      return
    }
  }
  await router.replace('/compositions/me')
})
</script>

<template>
  <div class="flex flex-1 items-center justify-center py-20">
    <Spinner class="size-6" />
  </div>
</template>
