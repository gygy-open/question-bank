import type { Component } from 'vue'

/** 「⋯」菜单（ActionMenu）与右键菜单（ActionContextMenu）共用的动作描述。 */
export interface MenuAction {
  key: string
  label: string
  icon?: Component
  destructive?: boolean
  disabled?: boolean
  separatorBefore?: boolean
  /**
   * 菜单完全关闭后再执行。用于会切换到行内输入框的动作：菜单打开期间会锁住焦点，
   * 关闭时又会把焦点还给「⋯」按钮，立即执行会让输入框刚聚焦就失焦（失焦即保存的输入框会直接退出编辑）。
   */
  afterClose?: boolean
  run: () => void
}

/** 统一处理菜单项的执行时机，两种菜单各自持有一份待执行状态。 */
export function useActionMenu() {
  let pending: (() => void) | null = null

  function runAction(action: MenuAction) {
    if (action.afterClose) pending = action.run
    else action.run()
  }

  /** 绑定到菜单内容的 close-auto-focus：有待执行动作时阻止焦点归还，再执行动作。 */
  function onCloseAutoFocus(event: Event) {
    if (!pending) return
    const run = pending
    pending = null
    event.preventDefault()
    run()
  }

  return { runAction, onCloseAutoFocus }
}
