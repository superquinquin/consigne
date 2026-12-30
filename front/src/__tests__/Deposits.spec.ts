import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import Deposits from '@/Deposits.vue'
import DepositProvider from '@/services/deposit.ts'

vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))

const STATE_KEY = 'SQQ_CONSIGNE_GLOBAL_STATE'

const line = (name: string, value: number) => ({
  product_name: name,
  return_value: value,
  returnable: true,
  canceled: false,
})

const ongoingDeposit = {
  status: 200,
  reasons: 'OK',
  data: {
    deposit: { closed: false },
    deposit_lines: [line('Fritz', 0.08), line('Fritz', 0.08), line('Pajottenlander', 0.2)],
  },
}

const answerWith = (status: number, body: unknown) =>
  vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify(body), { status }))

// Mounting the page is what a browser refresh does.
const refresh = async () => {
  const wrapper = mount(Deposits, { global: { provide: { DepositProvider }, stubs: { SearchUser: true } } })
  await flushPromises()
  return wrapper
}

const storedDepositId = () => JSON.parse(localStorage.getItem(STATE_KEY) ?? '{}').depositId

describe('resuming a deposit after a page refresh', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn())
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const user = { partnerId: 1, coopNumber: 101, fullName: 'ACCUEIL, Alice' }
    localStorage.setItem(
      STATE_KEY,
      JSON.stringify({ receiver: user, provider: user, depositId: 42 }),
    )
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
    localStorage.clear()
  })

  it('shows the products already scanned and their total', async () => {
    answerWith(200, ongoingDeposit)

    const text = (await refresh()).text()

    expect(text).toContain('2 x Fritz - 0.16 €')
    expect(text).toContain('Total : 0.36 €')
  })

  it('keeps the deposit when the API answers with an error, and resumes it later', async () => {
    answerWith(500, { status: 500, reasons: 'database unavailable' })
    const failed = await refresh()
    expect(storedDepositId()).toBe(42)
    failed.unmount()

    answerWith(200, ongoingDeposit)
    expect((await refresh()).text()).toContain('Total : 0.36 €')
  })

  it('forgets a deposit unknown to the API', async () => {
    answerWith(200, { status: 200, reasons: 'OK', data: null })

    await refresh()

    expect(storedDepositId()).toBeUndefined()
  })
})
