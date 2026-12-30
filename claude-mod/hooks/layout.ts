import type { Item } from '../types'

export type Piece = { index: number; text: string }
export type Row = Piece[]

const cells = (text: string) => {
  let width = 0
  for (const char of text) {
    const code = char.codePointAt(0) ?? 0
    width += code >= 0x1100 && !(code >= 0x2000 && code < 0x2e80) ? 2 : 1
  }
  return width
}

/** Wrap the phrases to rows, remembering which phrase each piece belongs to. */
export const wrap = (items: readonly Item[], columns: number): Row[] => {
  const rows: Row[] = []
  let row: Row = []
  let used = 0
  let line = -1
  const flush = () => {
    if (row.length > 0) rows.push(row)
    row = []
    used = 0
  }
  items.forEach((item, index) => {
    if (item.line !== line) {
      flush()
      if (item.gap && rows.length > 0) rows.push([])
      line = item.line
    }
    for (let word of item.text.split(' ')) {
      if (used > 0 && used + 1 + cells(word) > columns) flush()
      while (cells(word) > columns) {
        const head = [...word].slice(0, Math.max(1, Math.floor(columns / 2))).join('')
        rows.push([{ index, text: head }])
        word = word.slice(head.length)
      }
      const last = row[row.length - 1]
      if (last && last.index === index) last.text += ` ${word}`
      else {
        if (last) last.text += ' '
        row.push({ index, text: word })
      }
      used += (used > 0 ? 1 : 0) + cells(word)
    }
  })
  flush()
  return rows
}

/** The rows to show so that the current phrase is in view, near the top. */
export const visible = (rows: readonly Row[], current: number, room: number) => {
  const at = Math.max(0, rows.findIndex(row => row.some(piece => piece.index === current)))
  const first = Math.max(0, Math.min(at - Math.floor(room / 3), rows.length - room))
  return rows.slice(first, first + room)
}
