import type { Component } from 'vue'
import type { NodeViewProps } from '@tiptap/vue-3'

// Node views declare only the NodeViewProps subset they read; VueNodeViewRenderer passes the full set at runtime.
export const asNodeView = (component: Component) => component as Component<NodeViewProps>
