<script setup lang="ts">
import { ref, computed, nextTick, watch } from 'vue'
import { ChevronRight, ChevronDown, Plus, Pencil, Trash2, Folder, FolderOpen, Save, X, GripVertical } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import ActionMenu from '@/components/ActionMenu.vue'
import ActionContextMenu from '@/components/ActionContextMenu.vue'
import type { MenuAction } from '@/composables/useActionMenu'
import type { KnowledgePoint } from '@/types'
import ManagerKnowledgePointTreeItem from './KnowledgePointTreeItem.vue'

// Extend KnowledgePoint to include children for the tree view
interface KnowledgePointNode extends KnowledgePoint {
  children?: KnowledgePointNode[]
}

const { t } = useI18n()

const props = defineProps<{
  knowledgePoint: KnowledgePointNode
  level?: number
  editable?: boolean
  selectedId?: number | null
}>()

const emit = defineEmits<{
  (e: 'update', id: number, data: { name: string, slug: string }): void
  (e: 'delete', id: number): void
  (e: 'create', parentId: number, data: { name: string, slug: string }): void
  (e: 'move', draggedId: number, targetId: number): void
  (e: 'select', id: number): void
}>()

const isOpen = ref(false)
const hasChildren = computed(() => props.knowledgePoint.children && props.knowledgePoint.children.length > 0)
const isSelected = computed(() => props.selectedId === props.knowledgePoint.id)

// Reveal a selection made elsewhere (e.g. from the detail pane) by expanding its ancestors.
const containsId = (node: KnowledgePointNode, id: number): boolean =>
  (node.children ?? []).some(child => child.id === id || containsId(child, id))
watch(() => props.selectedId, (id) => {
  if (id != null && containsId(props.knowledgePoint, id)) isOpen.value = true
}, { immediate: true })

const select = () => {
  emit('select', props.knowledgePoint.id)
  if (hasChildren.value && !isOpen.value) isOpen.value = true
}

// --- Inline Edit State ---
const isEditing = ref(false)
const editName = ref('')
const editSlug = ref('')

// --- Inline Create State ---
const isCreating = ref(false)
const newName = ref('')
const newSlug = ref('')

// --- Drag & Drop State ---
const isDragOver = ref(false)

const toggleOpen = () => {
  if (hasChildren.value) {
    isOpen.value = !isOpen.value
  }
}

// --- Edit Handlers ---
const editInputRef = ref<any>(null)
const createInputRef = ref<any>(null)

const startEdit = async () => {
  editName.value = props.knowledgePoint.name
  editSlug.value = props.knowledgePoint.slug
  isEditing.value = true
  await nextTick()
  editInputRef.value?.$el?.focus()
}

const cancelEdit = () => {
  isEditing.value = false
}

const saveEdit = () => {
  if (!editName.value.trim() || !editSlug.value.trim()) return
  emit('update', props.knowledgePoint.id, { name: editName.value, slug: editSlug.value })
  isEditing.value = false
}

// --- Create Handlers ---
const startCreate = async () => {
  newName.value = ''
  newSlug.value = ''
  isCreating.value = true
  isOpen.value = true // Ensure children are visible
  await nextTick()
  createInputRef.value?.$el?.focus()
}

const cancelCreate = () => {
  isCreating.value = false
}

const saveCreate = () => {
  if (!newName.value.trim() || !newSlug.value.trim()) return
  emit('create', props.knowledgePoint.id, { name: newName.value, slug: newSlug.value })
  isCreating.value = false
  isOpen.value = true
}

// --- Drag & Drop Handlers ---
const onDragStart = (event: DragEvent) => {
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = 'move'
    event.dataTransfer.setData('text/plain', String(props.knowledgePoint.id))
    // Add a class to body or something to indicate dragging?
  }
}

const onDragOver = (event: DragEvent) => {
  // Prevent dropping on itself or its children (handled by logic, but visual feedback here)
  // We can't easily check children recursion here without more state, 
  // but we can at least allow the drop event.
  event.preventDefault()
  event.dataTransfer!.dropEffect = 'move'
  isDragOver.value = true
}

const onDragLeave = () => {
  isDragOver.value = false
}

const onDrop = (event: DragEvent) => {
  event.preventDefault()
  isDragOver.value = false
  const draggedId = Number(event.dataTransfer?.getData('text/plain'))
  if (draggedId && draggedId !== props.knowledgePoint.id) {
    emit('move', draggedId, props.knowledgePoint.id)
  }
}

// 「⋯」与右键菜单共用。新增子级最常用，在行尾另有单独的「+」；右键菜单里也列出，保证内容完整。
const menuActions = computed<MenuAction[]>(() => props.editable === false ? [] : [
  { key: 'edit', label: t('common.edit'), icon: Pencil, afterClose: true, run: startEdit },
  { key: 'delete', label: t('common.delete'), icon: Trash2, destructive: true, separatorBefore: true, run: () => emit('delete', props.knowledgePoint.id) },
])
const contextActions = computed<MenuAction[]>(() => menuActions.value.length === 0 ? [] : [
  { key: 'add-child', label: t('kpManager.addChild'), icon: Plus, afterClose: true, run: startCreate },
  ...menuActions.value,
])

// Auto-generate slug from name for convenience
watch(newName, (val) => {
  if (!isCreating.value) return
  // Simple slugify: lowercase, replace spaces with dashes
  newSlug.value = val.toLowerCase().replace(/\s+/g, '-')
})
</script>

<template>
  <div class="select-none">
    <!-- Node Row -->
    <ActionContextMenu :actions="contextActions" :disabled="isEditing">
    <div 
      class="flex items-center py-2 px-2 rounded-md group transition-colors border border-transparent"
      :class="{
        'bg-tint-soft text-tint-soft-foreground': isSelected && !isDragOver,
        'hover:bg-muted/60': !isSelected && !isDragOver,
        'bg-tint/10 border-tint/50': isDragOver
      }"
      :aria-current="isSelected || undefined"
      :style="{ paddingLeft: `${(level || 0) * 24 + 8}px` }"
      draggable="true"
      @dragstart.stop="onDragStart"
      @dragover.stop="onDragOver"
      @dragleave.stop="onDragLeave"
      @drop.stop="onDrop"
    >
      <!-- Drag Handle (Visual only, whole row is draggable) -->
      <GripVertical class="w-4 h-4 text-muted-foreground/50 mr-1 cursor-grab active:cursor-grabbing" />

      <!-- Expand/Collapse Icon -->
      <button 
        @click.stop="toggleOpen"
        :aria-label="isOpen ? t('common.collapse') : t('common.expand')"
        :aria-expanded="isOpen"
        class="mr-1 p-0.5 rounded-sm hover:bg-muted text-muted-foreground"
        :class="{ 'invisible': !hasChildren && !isCreating }"
      >
        <ChevronDown v-if="isOpen" class="w-4 h-4" />
        <ChevronRight v-else class="w-4 h-4" />
      </button>

      <!-- Folder Icon -->
      <div class="mr-2 text-tint/80">
        <FolderOpen v-if="isOpen" class="w-4 h-4" />
        <Folder v-else class="w-4 h-4" />
      </div>

      <!-- Content: Display or Edit Mode -->
      <div v-if="isEditing" class="flex-1 flex items-center gap-2 mr-2">
        <Input ref="editInputRef" v-model="editName" class="h-7 text-sm" :placeholder="t('common.name')" @keyup.enter="saveEdit" @keyup.esc="cancelEdit" />
        <Input v-model="editSlug" class="h-7 text-sm w-24" placeholder="Slug" @keyup.enter="saveEdit" @keyup.esc="cancelEdit" />
        <Button :aria-label="t('common.save')" size="icon" variant="ghost" class="h-7 w-7 text-success" @click.stop="saveEdit">
          <Save class="w-4 h-4" />
        </Button>
        <Button :aria-label="t('common.cancel')" size="icon" variant="ghost" class="h-7 w-7 text-muted-foreground" @click.stop="cancelEdit">
          <X class="w-4 h-4" />
        </Button>
      </div>

      <button v-else type="button" class="text-sm font-medium flex-1 truncate flex items-center text-left" @click="select">
        {{ knowledgePoint.name }}
        <!-- 触屏上「+」「⋯」常显，隐藏 slug 把宽度让给名称 -->
        <span class="ml-2 text-xs text-muted-foreground font-normal [@media(hover:none)]:hidden">
          /{{ knowledgePoint.slug }}
        </span>
      </button>

      <!-- 操作：鼠标悬停时出现，触屏常显；触屏用负外边距抵消放大的按钮，行高不变 -->
      <div v-if="!isEditing && editable !== false" class="flex items-center gap-1 [@media(hover:none)]:-my-1.5 [@media(hover:none)]:gap-0">
        <Button 
          variant="ghost" 
          size="icon" 
          class="size-7 opacity-0 transition-opacity group-hover:opacity-100 focus-visible:opacity-100 [@media(hover:none)]:size-10 [@media(hover:none)]:opacity-100"
          @click.stop="startCreate"
          :title="t('kpManager.addChild')"
          :aria-label="t('kpManager.addChild')"
        >
          <Plus class="size-3.5" />
        </Button>
        <ActionMenu :actions="menuActions" />
      </div>
    </div>
    </ActionContextMenu>

    <!-- Children Container -->
    <div v-if="isOpen">
      <!-- Existing Children -->
      <ManagerKnowledgePointTreeItem
        v-for="child in knowledgePoint.children"
        :key="child.id"
        :knowledge-point="child"
        :level="(level || 0) + 1"
        :editable="editable"
        :selected-id="selectedId"
        @select="(id) => $emit('select', id)"
        @update="(id, data) => $emit('update', id, data)"
        @delete="(id) => $emit('delete', id)"
        @create="(pid, data) => $emit('create', pid, data)"
        @move="(did, tid) => $emit('move', did, tid)"
      />

      <!-- Inline Create Form -->
      <div 
        v-if="isCreating" 
        class="flex items-center py-2 px-2 rounded-md bg-muted/30"
        :style="{ paddingLeft: `${((level || 0) + 1) * 24 + 8}px` }"
      >
        <div class="w-4 h-4 mr-1"></div> <!-- Indent for expand icon -->
        <div class="mr-2 text-muted-foreground">
          <Folder class="w-4 h-4" />
        </div>
        <div class="flex-1 flex items-center gap-2">
          <Input ref="createInputRef" v-model="newName" class="h-7 text-sm" :placeholder="t('kpManager.newChildName')" @keyup.enter="saveCreate" @keyup.esc="cancelCreate" />
          <Input v-model="newSlug" class="h-7 text-sm w-24" placeholder="Slug" @keyup.enter="saveCreate" @keyup.esc="cancelCreate" />
          <Button :aria-label="t('common.save')" size="icon" variant="ghost" class="h-7 w-7 text-success" @click="saveCreate">
            <Save class="w-4 h-4" />
          </Button>
          <Button :aria-label="t('common.cancel')" size="icon" variant="ghost" class="h-7 w-7 text-muted-foreground" @click="cancelCreate">
            <X class="w-4 h-4" />
          </Button>
        </div>
      </div>
    </div>
  </div>
</template>
