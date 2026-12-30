import { expect, test } from 'claude-code/testing'

import { visible, wrap } from '../hooks/layout'

const item = (text: string, line: number, gap = false) => ({ text, line, gap })
const PANE = {
  plugin: 'aloud',
  component: 'Pane',
  requestId: 'aloud',
  surface: 'terminal',
  props: {
    title: 'Aloud',
    isFocused: true,
    bodyColumns: 40,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 20 },
    view: {},
  },
} as const

test('wrapping keeps every word, within the width', () => {
  const items = [item('One two three four five.', 0), item('Six seven.', 0), item('x'.repeat(50), 1, true)]
  const rows = wrap(items, 12)
  const widths = rows.map(row => row.map(piece => piece.text).join('').trimEnd().length)
  expect(Math.max(...widths) <= 12).toBe(true)
  const text = rows.map(row => row.map(piece => piece.text).join('')).join(' ')
  expect(text.replace(/\s+/g, '')).toBe('Onetwothreefourfive.Sixseven.' + 'x'.repeat(50))
})

test('the current phrase stays in view', () => {
  const rows = wrap(Array.from({ length: 60 }, (_, n) => item(`Phrase ${n}.`, n)), 30)
  for (const current of [0, 1, 30, 58, 59]) {
    const shown = visible(rows, current, 9)
    expect(shown.length).toBe(9)
    expect(shown.some(row => row.some(piece => piece.index === current))).toBe(true)
  }
})

test('with nothing to read the pane says what to do', async $ => {
  const ui = await $.ui.mount(PANE)
  expect((await ui.find({ type: 'Text', text: /followed by/ })) !== undefined).toBe(true)
  await ui.unmount()
})
