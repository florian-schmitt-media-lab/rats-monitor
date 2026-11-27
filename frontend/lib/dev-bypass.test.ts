import { afterEach, describe, expect, it, vi } from 'vitest'
import { devBypassVerdict, headersWithSession } from './dev-bypass'

const LOOP = 'http://127.0.0.1:3106'

function h(host: string, xff?: string): Headers {
  const headers = new Headers({ host })
  if (xff !== undefined) headers.set('x-forwarded-for', xff)
  return headers
}

describe('devBypassVerdict', () => {
  afterEach(() => vi.unstubAllEnvs())

  it('ist außerhalb von next dev aus', () => {
    vi.stubEnv('NODE_ENV', 'test')
    expect(devBypassVerdict(h('localhost:3106', '127.0.0.1'), { __NEXT_PRIVATE_ORIGIN: LOOP }).allowed).toBe(false)
  })

  describe('unter next dev', () => {
    const on = () => vi.stubEnv('NODE_ENV', 'development')

    it('bleibt aus, wenn der Server nicht nur auf loopback lauscht', () => {
      on()
      const v = devBypassVerdict(h('localhost:3106', '127.0.0.1'), { __NEXT_PRIVATE_ORIGIN: 'http://localhost:3106' })
      expect(v).toMatchObject({ allowed: false })
      if (!v.allowed) expect(v.reason).toContain('loopback')
    })

    it('lässt localhost über loopback herein', () => {
      on()
      expect(devBypassVerdict(h('localhost:3106', '127.0.0.1'), { __NEXT_PRIVATE_ORIGIN: LOOP }).allowed).toBe(true)
    })

    it('lehnt einen fremden Host ab', () => {
      on()
      expect(devBypassVerdict(h('192.168.1.5:3106', '127.0.0.1'), { __NEXT_PRIVATE_ORIGIN: LOOP }).allowed).toBe(false)
    })

    it('lehnt eine Weiterleitungskette mit fremder Adresse ab', () => {
      on()
      expect(devBypassVerdict(h('localhost:3106', '127.0.0.1, 10.0.0.1'), { __NEXT_PRIVATE_ORIGIN: LOOP }).allowed).toBe(false)
    })

    it('lehnt fehlendes x-forwarded-for ab', () => {
      on()
      expect(devBypassVerdict(h('localhost:3106'), { __NEXT_PRIVATE_ORIGIN: LOOP }).allowed).toBe(false)
    })

    it('respektiert AUTH_DEV_BYPASS=off', () => {
      on()
      expect(devBypassVerdict(h('localhost:3106', '127.0.0.1'), { __NEXT_PRIVATE_ORIGIN: LOOP, AUTH_DEV_BYPASS: 'off' }).allowed).toBe(false)
    })

    it('ist auf Vercel aus', () => {
      on()
      expect(devBypassVerdict(h('localhost:3106', '127.0.0.1'), { __NEXT_PRIVATE_ORIGIN: LOOP, VERCEL: '1' }).allowed).toBe(false)
    })

    it('lehnt Anfragen fremder Seiten ab (CSRF)', () => {
      on()
      const cross = h('localhost:3106', '127.0.0.1')
      cross.set('sec-fetch-site', 'cross-site')
      expect(devBypassVerdict(cross, { __NEXT_PRIVATE_ORIGIN: LOOP }).allowed).toBe(false)
      const sameSite = h('localhost:3106', '127.0.0.1')
      sameSite.set('sec-fetch-site', 'same-site')
      expect(devBypassVerdict(sameSite, { __NEXT_PRIVATE_ORIGIN: LOOP }).allowed).toBe(false)
      const evil = h('localhost:3106', '127.0.0.1')
      evil.set('origin', 'https://evil.example')
      expect(devBypassVerdict(evil, { __NEXT_PRIVATE_ORIGIN: LOOP }).allowed).toBe(false)
      const nul = h('localhost:3106', '127.0.0.1')
      nul.set('origin', 'null')
      expect(devBypassVerdict(nul, { __NEXT_PRIVATE_ORIGIN: LOOP }).allowed).toBe(false)
    })

    it('lässt eigene Seite, eingetippte URL und Skripte ohne Browser-Header herein', () => {
      on()
      for (const site of ['same-origin', 'none']) {
        const req = h('localhost:3106', '127.0.0.1')
        req.set('sec-fetch-site', site)
        req.set('origin', 'http://localhost:3106')
        expect(devBypassVerdict(req, { __NEXT_PRIVATE_ORIGIN: LOOP }).allowed).toBe(true)
      }
    })

    it('akzeptiert *.localhost und IPv4-in-IPv6-Adressen', () => {
      on()
      expect(devBypassVerdict(h('app.localhost:3106', '::ffff:127.0.0.1'), { __NEXT_PRIVATE_ORIGIN: LOOP }).allowed).toBe(true)
    })
  })
})

describe('headersWithSession', () => {
  it('ersetzt ein vorhandenes Session-Cookie und behält die übrigen', () => {
    const out = headersWithSession(new Headers({ cookie: 'a=1; rmfb_auth=alt; b=2' }), 'rmfb_auth', 'neu')
    expect(out.get('cookie')).toBe('a=1; b=2; rmfb_auth=neu')
  })

  it('legt das Cookie an, wenn noch keins da ist', () => {
    expect(headersWithSession(new Headers(), 'rmfb_auth', 'neu').get('cookie')).toBe('rmfb_auth=neu')
  })
})
