/**
 * LDS Cloud's "Create my vast.ai account" step, rendered in both states of its
 * disclosure switch (SIGNUP_DISCLOSURE, utils/ldsCloud.js), the way
 * vast-key-guide-render.test.mjs renders CloudSignupNote. The switch is the
 * maintainer's pending decision: whichever way it goes, the page is ready.
 */
import assert from 'node:assert/strict'
import test from 'node:test'

import { render } from './support/mountJsx.mjs'

const { Account } = await import('../src/pages/LdsCloudPage.jsx')
const { SIGNUP_DISCLOSURE } = await import('../src/utils/ldsCloud.js')
const { VAST_REFERRAL_ID } = await import('../src/utils/vastReferral.js')

const hrefs = (html) => [...html.matchAll(/href="([^"]+)"/g)].map((m) => m[1])

test('switched off: the sign-up button carries the referral, and no disclosure renders', () => {
  const html = render(Account, { referralId: '12345', disclosure: false })
  assert.deepEqual(hrefs(html), ['https://cloud.vast.ai/?ref_id=12345', 'https://cloud.vast.ai/billing/?ref_id=12345'])
  assert.doesNotMatch(html, /referral link/)
})

test('switched on: the disclosure renders right under the sign-up button', () => {
  const html = render(Account, { referralId: '12345', disclosure: true })
  const button = html.indexOf('Create my vast.ai account')
  const disclosure = html.indexOf('Our vast.ai links are referral links')
  assert.ok(button >= 0 && disclosure > button, 'the disclosure follows the sign-up button')
  assert.ok(disclosure < html.indexOf('I have an account'), 'before the step moves on')
  assert.match(html, /pays this project 3%/)
})

test('switched on without a referral id: plain links and nothing to disclose', () => {
  const html = render(Account, { referralId: '', disclosure: true })
  assert.deepEqual(hrefs(html), ['https://cloud.vast.ai/', 'https://cloud.vast.ai/billing/'])
  assert.doesNotMatch(html, /referral/i)
})

test('the page renders the shipped switch with the shipped id', () => {
  const html = render(Account)
  for (const href of hrefs(html)) assert.equal(new URL(href).searchParams.get('ref_id') ?? '', VAST_REFERRAL_ID)
  assert.equal(/referral links/.test(html), SIGNUP_DISCLOSURE && VAST_REFERRAL_ID !== '')
})
