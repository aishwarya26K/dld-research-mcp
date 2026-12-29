import { createClient } from '@supabase/supabase-js'
import './style.css'

const projectUrl = import.meta.env.VITE_SUPABASE_URL
const publishableKey = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY
const app = document.querySelector<HTMLElement>('#app')!

function element<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  text?: string,
  className?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag)
  if (text !== undefined) node.textContent = text
  if (className) node.className = className
  return node
}

function shell(title: string, description: string): HTMLElement {
  app.replaceChildren()
  const card = element('section', undefined, 'card')
  card.append(
    element('p', 'DLD · RESEARCH ACCESS', 'eyebrow'),
    element('h1', title),
    element('p', description, 'lede'),
  )
  app.append(card)
  return card
}

function message(card: HTMLElement, text: string, kind: 'error' | 'info' = 'error') {
  card.querySelector('.message')?.remove()
  const notice = element('p', text, `message ${kind}`)
  notice.setAttribute('role', kind === 'error' ? 'alert' : 'status')
  card.append(notice)
}

function consentPath(authorizationId: string): string {
  return `/oauth/consent?authorization_id=${encodeURIComponent(authorizationId)}`
}

function authorizationId(): string | null {
  const value = new URLSearchParams(location.search).get('authorization_id')
  return value && value.length <= 2048 ? value : null
}

function redirectToClient(url: string): void {
  const target = new URL(url)
  const loopback = target.hostname === 'localhost' || target.hostname === '127.0.0.1'
  if (target.protocol !== 'https:' && !(target.protocol === 'http:' && loopback)) {
    throw new Error('The client returned an invalid redirect URL.')
  }
  location.assign(target.href)
}

if (!projectUrl || !publishableKey) {
  shell('Configuration needed', 'The Supabase project URL and publishable key must be configured for this site.')
} else {
  const supabase = createClient(projectUrl, publishableKey, {
    auth: { autoRefreshToken: true, persistSession: true, detectSessionInUrl: true },
  })

  async function showLogin(id: string) {
    const card = shell('Sign in', 'Sign in to review the application requesting access to DLD research.')
    const form = element('form')
    const emailLabel = element('label', 'Email address')
    const email = element('input')
    email.type = 'email'
    email.name = 'email'
    email.autocomplete = 'email'
    email.required = true
    emailLabel.append(email)
    const passwordLabel = element('label', 'Password')
    const password = element('input')
    password.type = 'password'
    password.name = 'password'
    password.autocomplete = 'current-password'
    password.required = true
    passwordLabel.append(password)
    const signIn = element('button', 'Sign in', 'primary')
    signIn.type = 'submit'
    const signUp = element('button', 'Create account', 'secondary')
    signUp.type = 'button'
    form.append(emailLabel, passwordLabel, signIn, signUp)
    card.append(form)

    form.addEventListener('submit', async (event) => {
      event.preventDefault()
      signIn.disabled = signUp.disabled = true
      const { error } = await supabase.auth.signInWithPassword({
        email: email.value.trim(), password: password.value,
      })
      signIn.disabled = signUp.disabled = false
      if (error) return message(card, error.message)
      location.replace(consentPath(id))
    })

    signUp.addEventListener('click', async () => {
      if (!email.reportValidity() || !password.reportValidity()) return
      signIn.disabled = signUp.disabled = true
      const { data, error } = await supabase.auth.signUp({
        email: email.value.trim(), password: password.value,
        options: { emailRedirectTo: `${location.origin}${consentPath(id)}` },
      })
      signIn.disabled = signUp.disabled = false
      if (error) return message(card, error.message)
      if (data.session) location.replace(consentPath(id))
      else message(card, 'Check your email to confirm your account, then return to this request.', 'info')
    })
  }

  async function showConsent(id: string) {
    const card = shell('Review access request', 'Loading the application and permissions…')
    const { data: { user }, error: userError } = await supabase.auth.getUser()
    if (userError || !user) {
      location.replace(`/login?authorization_id=${encodeURIComponent(id)}`)
      return
    }

    const { data, error } = await supabase.auth.oauth.getAuthorizationDetails(id)
    if (error || !data) return message(card, error?.message ?? 'This authorization request is invalid or expired.')
    if (!('authorization_id' in data)) {
      try { redirectToClient(data.redirect_url) }
      catch (cause) { message(card, cause instanceof Error ? cause.message : 'Invalid redirect URL.') }
      return
    }

    const name = data.client.name || 'An application'
    card.replaceChildren(
      element('p', 'DLD · RESEARCH ACCESS', 'eyebrow'),
      element('h1', 'Allow access?'),
      element('p', `${name} is requesting access on your behalf.`, 'lede'),
    )
    const details = element('dl', undefined, 'details')
    for (const [label, value] of [
      ['Application', name],
      ['Signed in as', user.email ?? user.id],
      ['Return address', data.redirect_uri],
      ['Requested identity scopes', data.scope || 'None specified'],
    ]) {
      details.append(element('dt', label), element('dd', value))
    }
    card.append(details)
    card.append(element('p', 'The DLD MCP provides registered-sales research. It does not provide active property listings.', 'note'))
    const actions = element('div', undefined, 'actions')
    const deny = element('button', 'Deny', 'secondary')
    const approve = element('button', 'Allow access', 'primary')
    actions.append(deny, approve)
    card.append(actions)

    async function decide(allow: boolean) {
      approve.disabled = deny.disabled = true
      const result = allow
        ? await supabase.auth.oauth.approveAuthorization(id)
        : await supabase.auth.oauth.denyAuthorization(id)
      if (result.error) {
        approve.disabled = deny.disabled = false
        return message(card, result.error.message)
      }
      try { redirectToClient(result.data.redirect_url) }
      catch (cause) {
        approve.disabled = deny.disabled = false
        message(card, cause instanceof Error ? cause.message : 'Invalid redirect URL.')
      }
    }
    approve.addEventListener('click', () => { void decide(true) })
    deny.addEventListener('click', () => { void decide(false) })
  }

  const id = authorizationId()
  if (!id) {
    shell('No access request', 'Start the connection from your MCP client to receive a valid authorization request.')
  } else if (location.pathname === '/login') {
    void showLogin(id)
  } else if (location.pathname === '/oauth/consent') {
    void showConsent(id)
  } else {
    location.replace(consentPath(id))
  }
}
