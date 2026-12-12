import { afterEach, describe, expect, it } from 'vitest'
import { topBarOffset } from '../useTopBarOffset'

function bar(position: string, height: number) {
  document.body.innerHTML = `<div class="bilah-atas" style="position: ${position}"></div>`
  document.querySelector<HTMLElement>('.bilah-atas')!.getBoundingClientRect = () => ({ height } as DOMRect)
}

describe('topBarOffset', () => {
  afterEach(() => { document.body.innerHTML = '' })

  it('is the height of the top bar while it sticks to the top', () => {
    bar('sticky', 56.4)
    expect(topBarOffset()).toBe(56)
  })

  it('is zero when the top bar scrolls away (narrow screens) or is missing', () => {
    bar('static', 56)
    expect(topBarOffset()).toBe(0)
    document.body.innerHTML = ''
    expect(topBarOffset()).toBe(0)
  })
})
