import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, CreditCard, LoaderCircle, LockKeyhole, X } from 'lucide-react'
import {
  cancelBillingSubscription,
  createBillingCheckout,
  fetchBillingMe,
  fetchBillingPlans,
  verifyBillingPayment,
  type BillingPlan,
  type CheckoutSession,
} from '@/services/api'

interface RazorpayResult {
  razorpay_payment_id: string
  razorpay_signature: string
  razorpay_order_id?: string
  razorpay_subscription_id?: string
}

interface RazorpayOptions {
  key: string
  name: string
  description: string
  amount?: number
  currency?: string
  order_id?: string
  subscription_id?: string
  prefill: { email?: string }
  handler: (result: RazorpayResult) => void
  modal: { ondismiss: () => void }
  theme: { color: string }
}

declare global {
  interface Window {
    Razorpay?: new (options: RazorpayOptions) => { open: () => void }
  }
}

const BILLING_PERIODS = [
  { id: 'monthly', label: 'Monthly' },
  { id: 'annual', label: 'Annual' },
  { id: 'one_time', label: 'One-time · 12 months' },
] as const

function loadRazorpay(): Promise<void> {
  if (window.Razorpay) return Promise.resolve()
  return new Promise((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>('script[data-razorpay-checkout]')
    if (existing) {
      existing.addEventListener('load', () => resolve(), { once: true })
      existing.addEventListener('error', () => reject(new Error('Could not load Razorpay Checkout')), { once: true })
      return
    }
    const script = document.createElement('script')
    script.src = 'https://checkout.razorpay.com/v1/checkout.js'
    script.dataset.razorpayCheckout = 'true'
    script.onload = () => resolve()
    script.onerror = () => reject(new Error('Could not load Razorpay Checkout'))
    document.body.appendChild(script)
  })
}

export default function PlansMode({ currentPlan, email }: { currentPlan: string; email?: string }) {
  const queryClient = useQueryClient()
  const { data, isLoading } = useQuery({ queryKey: ['billing-plans'], queryFn: fetchBillingPlans })
  const { data: billing } = useQuery({ queryKey: ['billing-me'], queryFn: fetchBillingMe, enabled: Boolean(email), retry: false })
  const [pending, setPending] = useState<string | null>(null)
  const [canceling, setCanceling] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const startCheckout = async (plan: 'edge' | 'intelligence', period: 'monthly' | 'annual' | 'one_time') => {
    const actionId = `${plan}:${period}`
    setPending(actionId)
    setError('')
    setNotice('')
    try {
      const checkout: CheckoutSession = await createBillingCheckout(plan, period)
      await loadRazorpay()
      if (!window.Razorpay) throw new Error('Razorpay Checkout did not initialize')
      const gateway = new window.Razorpay({
        key: checkout.key_id,
        name: 'QuantAI Research',
        description: `${plan === 'edge' ? 'Edge' : 'Intelligence'} · ${period}`,
        amount: checkout.amount,
        currency: checkout.currency,
        order_id: checkout.order_id,
        subscription_id: checkout.subscription_id,
        prefill: { email },
        theme: { color: '#14b8a6' },
        modal: { ondismiss: () => setPending(null) },
        handler: async (result) => {
          try {
            const verification = await verifyBillingPayment({
              payment_id: result.razorpay_payment_id,
              signature: result.razorpay_signature,
              order_id: result.razorpay_order_id,
              subscription_id: result.razorpay_subscription_id,
            })
            await queryClient.invalidateQueries({ queryKey: ['auth-me'] })
            setNotice(verification.status === 'pending_activation'
              ? 'Subscription authorization received. Access will activate when Razorpay starts the subscription.'
              : 'Payment verified. Your plan access is active.')
          } catch {
            setError('Payment was received, but verification did not finish. Contact support before paying again.')
          } finally {
            setPending(null)
          }
        },
      })
      gateway.open()
    } catch (checkoutError) {
      setError(checkoutError instanceof Error ? checkoutError.message : 'Could not start checkout')
      setPending(null)
    }
  }

  const cancelSubscription = async () => {
    setCanceling(true)
    setError('')
    try {
      const result = await cancelBillingSubscription()
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['billing-me'] }),
        queryClient.invalidateQueries({ queryKey: ['auth-me'] }),
      ])
      setNotice(`Cancellation scheduled. Your plan remains active until ${new Date(result.access_until).toLocaleDateString()}.`)
    } catch (cancelError) {
      setError(cancelError instanceof Error ? cancelError.message : 'Could not cancel subscription')
    } finally {
      setCanceling(false)
    }
  }

  if (isLoading) {
    return <div className="flex h-full items-center justify-center text-sm text-text-muted"><LoaderCircle size={16} className="mr-2 animate-spin" />Loading plans…</div>
  }

  const plans = data?.plans ?? []
  return (
    <div className="h-full overflow-y-auto px-6 py-6 lg:px-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-3 border-b border-border pb-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-accent">Access plans</p>
          <h1 className="mt-1 text-xl font-semibold text-text-primary">Choose your research access</h1>
        </div>
        <p className="text-xs text-text-muted">Current plan: <span className="font-semibold capitalize text-text-primary">{currentPlan}</span></p>
      </header>

      {notice && <p role="status" className="mb-4 rounded-md border border-bull/30 bg-bull-dim px-3 py-2 text-sm text-text-primary">{notice}</p>}
      {error && <p role="alert" className="mb-4 rounded-md border border-bear/30 bg-bear-dim px-3 py-2 text-sm text-text-primary">{error}</p>}

      {billing?.status === 'active' && billing.provider_subscription_id && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border border-border px-3 py-2.5">
          <p className="text-xs text-text-secondary">Recurring plan: <span className="capitalize text-text-primary">{billing.plan} · {billing.billing_period}</span></p>
          <button onClick={cancelSubscription} disabled={canceling} className="inline-flex min-h-8 items-center gap-1.5 border border-border px-2.5 text-xs text-text-secondary hover:border-bear hover:text-bear disabled:opacity-50">
            {canceling ? <LoaderCircle size={12} className="animate-spin" /> : <X size={12} />}
            Cancel at period end
          </button>
        </div>
      )}

      {!email && (
        <p className="mb-5 flex items-center gap-2 rounded-md border border-border bg-surface px-3 py-2.5 text-xs text-text-secondary">
          <LockKeyhole size={14} className="text-accent" /> Sign in with IBM / Cloud Pak SSO before purchasing a paid plan.
        </p>
      )}

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        {plans.map((plan) => (
          <PlanCard
            key={plan.id}
            plan={plan}
            isCurrent={currentPlan === plan.id}
            pending={pending}
            canPurchase={Boolean(email)}
            onPurchase={startCheckout}
            currency={data?.currency ?? 'INR'}
          />
        ))}
      </div>
      <p className="mt-5 text-[11px] leading-5 text-text-muted">Plan benefits marked “Coming soon” are not yet available. One-time purchases grant 12 months. Subscription access follows Razorpay subscription status.</p>
    </div>
  )
}

function PlanCard({
  plan,
  isCurrent,
  pending,
  canPurchase,
  onPurchase,
  currency,
}: {
  plan: BillingPlan
  isCurrent: boolean
  pending: string | null
  canPurchase: boolean
  onPurchase: (plan: 'edge' | 'intelligence', period: 'monthly' | 'annual' | 'one_time') => void
  currency: string
}) {
  const formatPrice = (period: 'monthly' | 'annual' | 'one_time') => {
    const price = plan.prices[period]
    if (!price) return null
    const formatted = new Intl.NumberFormat('en-IN', {
      style: 'currency',
      currency: price.currency || currency,
      maximumFractionDigits: 2,
    }).format(price.amount / 100)
    return `${formatted}${period === 'monthly' ? '/month' : period === 'annual' ? '/year' : '/12 months'}`
  }

  return (
    <section className="flex min-w-0 flex-col border border-border bg-surface p-4">
      <div className="mb-4 flex items-start justify-between gap-2">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-wider text-text-muted">{plan.id === 'discover' ? 'Free' : plan.id === 'edge' ? 'Paid' : 'Premium'}</p>
          <h2 className="mt-1 text-lg font-semibold text-text-primary">{plan.name}{plan.id === 'intelligence' && <span className="ml-1 text-accent">✦</span>}</h2>
          <p className="text-xs text-text-secondary">{plan.subtitle}</p>
        </div>
        {isCurrent && <span className="rounded border border-accent/30 px-2 py-1 text-[10px] font-medium text-accent">Current</span>}
      </div>

      <ul className="flex-1 space-y-2 border-t border-border pt-3">
        {plan.features.map((feature) => (
          <li key={feature.id} className={`flex items-start gap-2 text-xs ${feature.included ? 'text-text-primary' : 'text-text-muted'}`}>
            {feature.included ? <Check size={13} className="mt-0.5 shrink-0 text-bull" /> : <X size={13} className="mt-0.5 shrink-0 text-text-muted" />}
            <span className="min-w-0 flex-1">{feature.label}{!feature.available && feature.included && <span className="ml-1 text-[10px] text-gold">Coming soon</span>}</span>
          </li>
        ))}
      </ul>

      {plan.id !== 'discover' && (
        <div className="mt-4 border-t border-border pt-3">
          <p className="mb-2 text-[10px] uppercase tracking-wider text-text-muted">Billing option</p>
          <div className="flex flex-wrap gap-2">
            {BILLING_PERIODS.map((period) => {
              const configured = plan.checkout_options[period.id]
              const actionId = `${plan.id}:${period.id}`
              return (
                <button
                  key={period.id}
                  disabled={!configured || !canPurchase || Boolean(pending)}
                  onClick={() => {
                    if (plan.id !== 'discover') onPurchase(plan.id, period.id)
                  }}
                  title={!configured ? 'Billing is not configured for this option' : !canPurchase ? 'Sign in to purchase' : period.label}
                  className="inline-flex min-h-9 items-center gap-1.5 border border-border px-2.5 py-1.5 text-[11px] text-text-secondary enabled:hover:border-accent enabled:hover:text-accent disabled:cursor-not-allowed disabled:opacity-40"
                >
                  {pending === actionId ? <LoaderCircle size={12} className="animate-spin" /> : <CreditCard size={12} />}
                  {period.label}{formatPrice(period.id) && ` · ${formatPrice(period.id)}`}
                </button>
              )
            })}
          </div>
        </div>
      )}
    </section>
  )
}