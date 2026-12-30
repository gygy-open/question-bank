<script setup lang="ts">
// 下载菜单里的选项:导出的卷头带姓名、学号栏,便于收卷后认名。
import { DropdownMenuCheckboxItem, DropdownMenuSeparator } from '@/components/ui/dropdown-menu'
import { includeStudentFields, setIncludeStudentFields } from '@/composables/useCompositionExport'

const { t } = useI18n()
</script>

<template>
  <DropdownMenuSeparator />
  <DropdownMenuCheckboxItem
    :model-value="includeStudentFields"
    @update:model-value="(v) => setIncludeStudentFields(v === true)"
    @select="(event: Event) => event.preventDefault()"
  >
    {{ t('assessments.downloadPaper.studentFields') }}
  </DropdownMenuCheckboxItem>
</template>
